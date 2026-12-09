"""Evidence-only answers for date questions ("what was I doing on 8th November?").

Rules this module enforces:
  * Only stored facts are reported: capture time, item type, file name, GPS (if stored)
    and text found in the item (OCR / note text). Nothing is inferred or invented.
  * Items whose date is unreliable (the app only knew the upload time) are never placed
    on a calendar date.
  * Each requested date is answered separately: data where it exists, an explicit
    "No data found for <date>." where it does not.
  * An "event" is only mentioned when there is enough evidence: at least MIN_EVENT_ITEMS
    items spanning at least MIN_EVENT_SPAN_MINUTES minutes inside one stored event.
  * No LLM is involved, so the answer cannot contain anything that is not in the data.

The rendering is pure (no database) so it can be unit-tested; ``answer_date_question``
adds the database query and builds the API response.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from app.intelligence.date_parser import DateWindow

MIN_EVENT_ITEMS = 3
MIN_EVENT_SPAN_MINUTES = 10
GAP_HOURS = 3
MAX_ITEMS_PER_DAY = 8
MAX_CITATIONS = 25
DETAIL_MAX_DAYS = 7
DAILY_COUNT_MAX_DAYS = 62

_TYPE_LABELS = {
    "photo": "Photo",
    "screenshot": "Screenshot",
    "document": "Document",
    "note": "Note",
    "audio": "Audio",
}


def wall_clock(dt: datetime | None) -> datetime | None:
    """Normalise to naive wall-clock time (matches how capture times are stored)."""
    if dt is None:
        return None
    return dt.replace(tzinfo=None)


def _fmt_day_short(d: datetime) -> str:
    return f"{d.strftime('%a')} {d.day} {calendar.month_abbr[d.month]} {d.year}"


def _fmt_day_plain(d: datetime) -> str:
    return f"{d.day} {calendar.month_name[d.month]} {d.year}"


def _clean_text(mem: Any, limit: int = 90) -> str | None:
    raw = getattr(mem, "extracted_text", None) or getattr(mem, "content", None) or ""
    flat = " ".join(str(raw).split())
    if not flat:
        return None
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "\u2026"


def describe_item(mem: Any) -> str:
    """One factual line for a memory: time \u00b7 type \u00b7 file \u00b7 GPS \u00b7 text found."""
    dt = wall_clock(mem.captured_at)
    parts = [dt.strftime("%H:%M") if dt else "unknown time"]
    parts.append(_TYPE_LABELS.get(mem.source_type, str(mem.source_type).title()))
    parts.append(mem.file_name)
    lat, lon = getattr(mem, "latitude", None), getattr(mem, "longitude", None)
    if lat is not None and lon is not None:
        parts.append(_place_label(lat, lon) or f"GPS {lat:.4f}, {lon:.4f}")
    text = _clean_text(mem)
    if text:
        parts.append(f'text found: "{text}"')
    return " \u00b7 ".join(parts)


def _squash(text: Any) -> str:
    """Lower-case letters and digits only, so OCR text without spaces still matches."""
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def entity_in_item_text(value: Any, mem: Any) -> bool:
    """True only if the entity really appears in the text found inside this item.

    Stored entities can come from guesses (file names, keyword lists, visual labels). Anything
    shown to the user as "mentioned in the text" or used for an event title must be provable
    from the item's own OCR/note text.
    """
    needle = _squash(value)
    if len(needle) < 3:
        return False
    haystack = _squash(" ".join(str(x) for x in (getattr(mem, "extracted_text", None), getattr(mem, "content", None)) if x))
    return needle in haystack


def _event_links(mem: Any) -> list[Any]:
    return list(getattr(mem, "event_links", None) or [])


@dataclass
class RenderedAnswer:
    text: str
    facts: list[str] = field(default_factory=list)
    shown: list[Any] = field(default_factory=list)  # memories to cite, in display order
    qualifying_event_ids: set[str] = field(default_factory=set)
    event_titles: dict[str, str] = field(default_factory=dict)
    any_data: bool = False


_FILLER_WORDS = {
    "photograph", "photo", "image", "screenshot", "with", "gps", "camera", "exif", "metadata",
    "and", "taken", "using", "a", "the", "of", "from", "location", "coordinates", "at", "size",
    "resolution", "pixels", "by", "in", "on",
}


def _is_generic_description(text: str) -> bool:
    """True for placeholders like 'Photograph (1600x2133) with GPS (22.7, 83.9).' that only
    restate file metadata and say nothing about what the picture shows."""
    cleaned = re.sub(r"\(\s*-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\s*\)", " ", text)
    cleaned = re.sub(r"\(?\d+\s*x\s*\d+\)?", " ", cleaned)
    words = re.findall(r"[a-z]+", cleaned.lower())
    return all(w in _FILLER_WORDS for w in words)


def _place_label(lat: float, lon: float, allow_online: bool = False) -> str | None:
    """Place name for a coordinate, or None. Isolated so tests can replace it."""
    try:
        from app.intelligence.places import place_name

        return place_name(lat, lon, allow_online=allow_online)
    except Exception:  # noqa: BLE001
        return None


def _visual_tag_sentence(items: list[Any]) -> str | None:
    """Automatic visual tags (guesses) for the images. Isolated so tests can replace it."""
    try:
        from app.intelligence.visual_tags import summarize_visual_tags

        return summarize_visual_tags(items)
    except Exception:  # noqa: BLE001
        return None


_ENTITY_LABELS = (
    ("people", "people"),
    ("locations", "places"),
    ("organizations", "organizations"),
    ("event_names", "events"),
    ("activities", "activities"),
)
_PLURALS = {"photo": "photos", "screenshot": "screenshots", "document": "documents", "note": "notes", "audio": "audio clips"}


def _count_phrase(items: list[Any]) -> str:
    counts: dict[str, int] = {}
    for m in items:
        counts[m.source_type] = counts.get(m.source_type, 0) + 1
    parts = []
    for kind, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        parts.append(f"{n} {kind if n == 1 else _PLURALS.get(kind, kind + 's')}")
    if len(parts) > 1:
        return ", ".join(parts[:-1]) + " and " + parts[-1]
    return parts[0] if parts else "items"


def summarize_items(items: list[Any]) -> str:
    """Short factual summary built only from stored data. It never says what 'happened'."""
    if not items:
        return ""
    times = sorted(t for t in (wall_clock(m.captured_at) for m in items) if t)
    sentence = f"{_count_phrase(items)}"
    if times:
        first, last = times[0], times[-1]
        if first.date() != last.date():
            sentence += (
                f" captured between {first.day} {calendar.month_abbr[first.month]} {first.strftime('%H:%M')}"
                f" and {last.day} {calendar.month_abbr[last.month]} {last.strftime('%H:%M')}"
            )
        elif first.strftime("%H:%M") == last.strftime("%H:%M"):
            sentence += f" captured at {first.strftime('%H:%M')}"
        else:
            sentence += f" captured between {first.strftime('%H:%M')} and {last.strftime('%H:%M')}"
    sentence += "."
    details: list[str] = []

    # text found inside the items (OCR text, note text)
    snippets: list[str] = []
    for m in items:
        text = _clean_text(m, limit=70)
        if text and text not in snippets:
            snippets.append(text)
    if snippets:
        shown = "; ".join(f'"{t}"' for t in snippets[:3])
        more = f" (+{len(snippets) - 3} more)" if len(snippets) > 3 else ""
        details.append(f"Text found in them: {shown}{more}.")

    # names / places mentioned in that text (from the stored entity extraction)
    tally: dict[str, dict[str, int]] = {}
    for m in items:
        ents = (getattr(m, "metadata_json", None) or {}).get("entities") or {}
        for key, label in _ENTITY_LABELS:
            for value in ents.get(key) or []:
                v = " ".join(str(value).split())
                if v and entity_in_item_text(v, m):
                    bucket = tally.setdefault(label, {})
                    bucket[v] = bucket.get(v, 0) + 1
    mention_parts = []
    for _, label in _ENTITY_LABELS:
        bucket = tally.get(label)
        if bucket:
            top = [v for v, _ in sorted(bucket.items(), key=lambda kv: (-kv[1], kv[0]))[:4]]
            mention_parts.append(f"{label}: {', '.join(top)}")
    if mention_parts:
        details.append("Mentioned in that text - " + "; ".join(mention_parts) + ".")

    # real descriptions only (ignore the generic 'Photograph (1600x2133)' placeholder)
    descs = []
    for m in items:
        d = " ".join(str(getattr(m, "image_description", None) or "").split())
        if d and not _is_generic_description(d) and d not in descs:
            descs.append(d)
    if descs:
        details.append("Descriptions: " + "; ".join(descs[:2]) + ".")

    # what the pictures look like (automatic guesses, clearly labelled)
    visual = _visual_tag_sentence(items)
    if visual:
        details.append(visual)

    # location coverage, with place names instead of raw coordinates
    gps = [(m.latitude, m.longitude) for m in items if getattr(m, "latitude", None) is not None and getattr(m, "longitude", None) is not None]
    if gps:
        names: list[str] = []
        looked_up = 0
        for lat, lon in gps:
            if looked_up >= 4:  # keep the answer fast: at most 4 online lookups per summary
                break
            name = _place_label(lat, lon, allow_online=True)
            looked_up += 1
            if name and name not in names:
                names.append(name)
        if names:
            details.append(
                f"Location was recorded for {len(gps)} of {len(items)} item(s): {'; '.join(names[:4])}."
            )
        else:
            lat = sorted(g[0] for g in gps)[len(gps) // 2]
            lon = sorted(g[1] for g in gps)[len(gps) // 2]
            details.append(
                f"Location was recorded for {len(gps)} of {len(items)} item(s), around {lat:.2f}, {lon:.2f} "
                "(place name unavailable)."
            )
    else:
        details.append("No location data was recorded for these items.")

    if not snippets and not tally and not descs and not visual:
        details.append("No readable text was found in them, so nothing more can be said about what they show.")

    return sentence + " " + " ".join(details)


def _gap_lines(day_items: list[Any]) -> list[str]:
    times = [wall_clock(m.captured_at) for m in day_items]
    lines: list[str] = []
    for a, b in zip(times, times[1:]):
        if a and b and (b - a) >= timedelta(hours=GAP_HOURS):
            lines.append(f"No data found between {a.strftime('%H:%M')} and {b.strftime('%H:%M')}.")
    return lines


def _event_assessment(day_items: list[Any], result: RenderedAnswer) -> str:
    """Return one sentence about event evidence for a day's items (never a story)."""
    by_event: dict[str, list[Any]] = {}
    titles: dict[str, str] = {}
    for m in day_items:
        for link in _event_links(m):
            by_event.setdefault(link.event_id, []).append(m)
            ev = getattr(link, "event", None)
            if ev is not None and getattr(ev, "title", None):
                titles[link.event_id] = ev.title

    for ev_id, mems in by_event.items():
        times = [wall_clock(x.captured_at) for x in mems if x.captured_at]
        if len(mems) >= MIN_EVENT_ITEMS and times and (max(times) - min(times)) >= timedelta(minutes=MIN_EVENT_SPAN_MINUTES):
            result.qualifying_event_ids.add(ev_id)
            result.event_titles[ev_id] = titles.get(ev_id, "Untitled event")
            return (
                f"{len(mems)} of these items were grouped by LifeCache into the event "
                f"'{titles.get(ev_id, 'Untitled event')}'. The grouping is automatic and may be imperfect."
            )

    n = len(day_items)
    times = [wall_clock(x.captured_at) for x in day_items if x.captured_at]
    span_ok = bool(times) and (max(times) - min(times)) >= timedelta(minutes=MIN_EVENT_SPAN_MINUTES)
    if n >= MIN_EVENT_ITEMS and span_ok:
        return (
            "There are enough items to form an event, but no LifeCache event covers them yet "
            "(event reconstruction may not have run)."
        )
    return (
        f"Not enough evidence to reconstruct an event: {n} item(s) found, and at least "
        f"{MIN_EVENT_ITEMS} items spanning {MIN_EVENT_SPAN_MINUTES}+ minutes are needed."
    )


def _render_day_block(day: datetime, day_items: list[Any], result: RenderedAnswer, header: str) -> list[str]:
    lines = [f"{header} \u2014 {len(day_items)} item(s) found."]
    lines.append("Summary: " + summarize_items(day_items))
    lines.append("Details:")
    for mem in day_items[:MAX_ITEMS_PER_DAY]:
        line = describe_item(mem)
        lines.append(f"\u2022 {line}")
        result.facts.append(f"{_fmt_day_plain(day)}: {line}")
        result.shown.append(mem)
    hidden = len(day_items) - MAX_ITEMS_PER_DAY
    if hidden > 0:
        lines.append(f"\u2022 \u2026and {hidden} more item(s) that day. Ask about this exact date to see them all.")
    times = [wall_clock(m.captured_at) for m in day_items if m.captured_at]
    if times:
        lines.append(f"Items span {min(times).strftime('%H:%M')}\u2013{max(times).strftime('%H:%M')}.")
    lines.extend(_gap_lines(day_items))
    lines.append(_event_assessment(day_items, result))
    return lines


def _render_window(window: DateWindow, items: list[Any], result: RenderedAnswer) -> list[str]:
    if not window.valid:
        return [f"No data found for {window.label}: {window.note or 'invalid date'}."]

    suffix = " That date is in the future." if window.in_future else ""
    if not items:
        return [f"No data found for {window.label}.{suffix}"]

    result.any_data = True
    lines: list[str] = []
    if window.note:
        lines.append(f"Note: {window.note}.")

    # group by calendar day
    by_day: dict[datetime, list[Any]] = {}
    for m in items:
        d = wall_clock(m.captured_at)
        by_day.setdefault(datetime(d.year, d.month, d.day), []).append(m)

    if window.days <= DETAIL_MAX_DAYS:
        if window.days > 1:
            lines.append(f"{window.label}: {len(items)} item(s) found on {len(by_day)} day(s).")
        empty_days: list[str] = []
        d = window.start
        while d < window.end:
            day_items = by_day.get(d)
            if day_items:
                header = window.label if window.days == 1 else _fmt_day_short(d)
                lines.extend(_render_day_block(d, day_items, result, header))
                lines.append(f"No other data found for {_fmt_day_plain(d)}.")
            else:
                empty_days.append(_fmt_day_plain(d))
            d += timedelta(days=1)
        if window.days > 1 and empty_days:
            lines.append("No data found for: " + ", ".join(empty_days) + ".")
        return lines

    if window.days <= DAILY_COUNT_MAX_DAYS:
        lines.append(f"{window.label}: {len(items)} item(s) found on {len(by_day)} day(s).")
        counts = ", ".join(f"{d.day} {calendar.month_abbr[d.month]} ({len(v)})" for d, v in sorted(by_day.items()))
        lines.append(f"Days with data: {counts}.")
        lines.append("All other days in this period have no data. Ask about a specific date or week for details.")
    else:
        lines.append(f"{window.label}: {len(items)} item(s) found.")
        by_month: dict[tuple[int, int], int] = {}
        for d, v in by_day.items():
            by_month[(d.year, d.month)] = by_month.get((d.year, d.month), 0) + len(v)
        counts = ", ".join(f"{calendar.month_name[m]} {y} ({n})" for (y, m), n in sorted(by_month.items()))
        lines.append(f"Items per month: {counts}.")
        lines.append("Months not listed have no data. Ask about a specific date or week for details.")

    # cite a small sample so the user can open real items
    for m in items[:MAX_ITEMS_PER_DAY]:
        result.shown.append(m)
        result.facts.append(f"{_fmt_day_plain(wall_clock(m.captured_at))}: {describe_item(m)}")
    return lines


def render_timeline_answer(
    windows: list[DateWindow],
    items_by_window: list[list[Any]],
    excluded_unreliable: int = 0,
    type_filter: list[str] | None = None,
) -> RenderedAnswer:
    """Build the full answer text from windows and the (already filtered) items in each."""
    result = RenderedAnswer(text="")
    lines: list[str] = ["From your LifeCache records only (nothing is assumed):"]
    if type_filter:
        lines.append(f"Showing only: {', '.join(type_filter)} (as requested).")

    for window, items in zip(windows, items_by_window):
        lines.append("")
        lines.extend(_render_window(window, items, result))

    if excluded_unreliable:
        lines.append("")
        lines.append(
            f"{excluded_unreliable} item(s) have no reliable capture date (only the upload time is known), "
            "so they cannot be placed on a date and were left out."
        )

    # cap citations
    result.shown = result.shown[:MAX_CITATIONS]
    result.text = "\n".join(lines).strip()
    return result


def select_items_for_windows(
    memories: list[Any],
    windows: list[DateWindow],
    type_filter: list[str] | None = None,
) -> tuple[list[list[Any]], int]:
    """Assign memories to windows by capture time. Returns (items per window, excluded count)."""
    items_by_window: list[list[Any]] = [[] for _ in windows]
    excluded: set[str] = set()
    ordered = sorted(
        (m for m in memories if m.captured_at is not None),
        key=lambda m: wall_clock(m.captured_at),
    )
    for m in ordered:
        if type_filter and m.source_type not in type_filter:
            continue
        dt = wall_clock(m.captured_at)
        for idx, w in enumerate(windows):
            if not w.valid or not (w.start <= dt < w.end):
                continue
            if ((getattr(m, "metadata_json", None) or {}).get("timestamp_source")) == "upload_time":
                excluded.add(m.id)
                continue
            items_by_window[idx].append(m)
    return items_by_window, len(excluded)


def answer_date_question(db, user_id: str, question: str, windows: list[DateWindow]):
    """Query memories for the requested dates and return an evidence-only response."""
    from sqlalchemy.orm import joinedload

    from app.api.events import serialize_event
    from app.config import get_settings
    from app.intelligence.retrieval import parse_query_intent
    from app.models.event import Event, EventMemory
    from app.models.memory import Memory
    from app.schemas.assistant import AssistantAskResponse, CitationItem

    settings = get_settings()
    valid = [w for w in windows if w.valid]
    memories: list[Any] = []
    if valid:
        lo = min(w.start for w in valid) - timedelta(days=1)
        hi = max(w.end for w in valid) + timedelta(days=1)
        memories = (
            db.query(Memory)
            .options(joinedload(Memory.event_links).joinedload(EventMemory.event))
            .filter(
                Memory.user_id == user_id,
                Memory.processing_status == "completed",
                Memory.captured_at >= lo,
                Memory.captured_at <= hi,
            )
            .all()
        )

    type_filter = parse_query_intent(question).preferred_source_types or None
    items_by_window, excluded = select_items_for_windows(memories, windows, type_filter)
    rendered = render_timeline_answer(windows, items_by_window, excluded, type_filter)

    event_for_memory: dict[str, tuple[str | None, str | None]] = {}
    for mem in rendered.shown:
        ev_id = next((l.event_id for l in _event_links(mem) if l.event_id in rendered.qualifying_event_ids), None)
        event_for_memory[mem.id] = (ev_id, rendered.event_titles.get(ev_id) if ev_id else None)

    citations = [
        CitationItem(
            memory_id=m.id,
            file_name=m.file_name,
            source_type=m.source_type,
            captured_at=m.captured_at,
            excerpt=describe_item(m),
            relevance_score=1.0,
            file_url=f"{settings.API_PREFIX}/memories/{m.id}/file",
            event_id=event_for_memory[m.id][0],
            event_title=event_for_memory[m.id][1],
        )
        for m in rendered.shown
    ]

    related_events = []
    if rendered.qualifying_event_ids:
        related_events = (
            db.query(Event)
            .options(joinedload(Event.memory_links).joinedload(EventMemory.memory))
            .filter(Event.user_id == user_id, Event.id.in_(list(rendered.qualifying_event_ids)))
            .all()
        )

    return AssistantAskResponse(
        question=question,
        answer=rendered.text,
        sufficient_evidence=rendered.any_data,
        evidence_status="grounded" if rendered.any_data else "insufficient_evidence",
        generation_mode="deterministic_timeline",
        confirmed_facts=rendered.facts,
        inferences=[],
        citations=citations,
        related_events=[serialize_event(e) for e in related_events],
    )

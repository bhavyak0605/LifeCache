"""Weighted multi-signal Event Reconstruction Engine with DBSCAN clustering and cohesion guards."""

import calendar
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Callable

from sqlalchemy.orm import Session, joinedload

from app.config import Settings, get_settings
from app.intelligence.evidence_timeline import (
    MIN_EVENT_ITEMS,
    MIN_EVENT_SPAN_MINUTES,
    entity_in_item_text,
    summarize_items,
)
from app.intelligence.similarity import (
    cosine_similarity,
    entity_overlap_score,
    geo_similarity,
    temporal_similarity,
)
from app.models.event import Event, EventMemory
from app.models.memory import Memory

logger = logging.getLogger("lifecache.events")

# Two memories are only compared when they were captured within this many hours of each other.
# Real events are local in time, and this keeps reconstruction fast for large galleries.
MAX_PAIR_GAP_HOURS = 8.0
# A quiet stretch longer than this ends an event, so a chain of loosely related items can never
# stretch one "event" across a whole day or more.
SPLIT_GAP_HOURS = 4.0


@dataclass
class PairwiseSignal:
    temporal_score: float
    semantic_score: float
    entity_score: float
    geo_score: float
    cross_modal_score: float
    weighted_score: float
    can_link: bool
    shared_entities: list[str] = field(default_factory=list)
    distance_km: float | None = None
    time_diff_hours: float | None = None
    reasons: list[str] = field(default_factory=list)


def _memory_entity_sets(memory: Memory) -> tuple[set[str], set[str]]:
    entities_dict = (memory.metadata_json or {}).get("entities") or {}
    entity_tokens: set[str] = set()
    for key in ("people", "locations", "organizations", "event_names", "activities"):
        for val in entities_dict.get(key) or []:
            cleaned = str(val).strip().lower()
            if cleaned:
                entity_tokens.add(cleaned)
    keywords = {
        str(k).strip().lower()
        for k in (entities_dict.get("keywords") or [])
        if str(k).strip()
    }
    return entity_tokens, keywords


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def compute_pairwise_signals(
    mem_a: Memory,
    mem_b: Memory,
    settings: Settings | None = None,
    link_threshold: float = 0.36,
) -> PairwiseSignal:
    """Compute multi-modal pairwise similarity and anti-false-merge cohesion decision."""
    cfg = settings or get_settings()

    dt_a = _ensure_utc(mem_a.captured_at or mem_a.created_at)
    dt_b = _ensure_utc(mem_b.captured_at or mem_b.created_at)
    t_score = temporal_similarity(dt_a, dt_b)
    diff_hours = round(abs((dt_a - dt_b).total_seconds()) / 3600.0, 2) if (dt_a and dt_b) else None

    # Text semantic similarity (384-d) and visual similarity (512-d)
    text_sim = cosine_similarity(mem_a.text_embedding, mem_b.text_embedding)
    img_sim = cosine_similarity(mem_a.image_embedding, mem_b.image_embedding)

    # Combine available semantic modalities without penalizing cross-modal doc-image pairs
    semantic_candidates = [s for s in (text_sim, img_sim) if s > 0.0]
    sem_score = max(semantic_candidates) if semantic_candidates else 0.0
    if text_sim > 0.0 and img_sim > 0.0:
        sem_score = (0.65 * text_sim) + (0.35 * img_sim)

    ent_a, kw_a = _memory_entity_sets(mem_a)
    ent_b, kw_b = _memory_entity_sets(mem_b)
    ent_score, shared_entities = entity_overlap_score(ent_a, ent_b, kw_a, kw_b)

    g_score, dist_km = geo_similarity(mem_a.latitude, mem_a.longitude, mem_b.latitude, mem_b.longitude)

    # Adaptive normalization over active weights when GPS or image modalities are absent
    active_weights = {
        "temporal": cfg.WEIGHT_TEMPORAL,
        "semantic": cfg.WEIGHT_SEMANTIC,
        "entity": cfg.WEIGHT_ENTITY,
    }
    active_scores = {
        "temporal": t_score,
        "semantic": sem_score,
        "entity": ent_score,
    }
    if dist_km is not None:
        active_weights["geo"] = cfg.WEIGHT_GEO
        active_scores["geo"] = g_score

    weight_sum = sum(active_weights.values()) or 1.0
    weighted = sum(active_weights[k] * active_scores[k] for k in active_weights) / weight_sum

    # Anti-false-merge guard: NEVER link unrelated memories solely due to same-day timestamp!
    has_content_corroboration = (
        sem_score >= 0.30
        or ent_score >= 0.16
        or (g_score >= 0.65 and t_score >= 0.45)
    )
    # Also veto linking if both have GPS coordinates and they are > 5 km apart with weak semantic link
    far_apart_veto = dist_km is not None and dist_km > 5.0 and ent_score < 0.35

    can_link = (weighted >= link_threshold) and has_content_corroboration and not far_apart_veto

    reasons: list[str] = []
    if diff_hours is not None and t_score >= 0.35:
        reasons.append(f"Captured within {diff_hours:.1f} hours")
    if sem_score >= 0.30:
        reasons.append(f"Semantic similarity {sem_score:.2f}")
    if shared_entities:
        reasons.append(f"Shared context: {', '.join(shared_entities[:4])}")
    if dist_km is not None and g_score >= 0.4:
        reasons.append(f"Location within {dist_km:.2f} km")

    return PairwiseSignal(
        temporal_score=round(t_score, 4),
        semantic_score=round(sem_score, 4),
        entity_score=round(ent_score, 4),
        geo_score=round(g_score, 4),
        cross_modal_score=round(img_sim, 4),
        weighted_score=round(weighted, 4),
        can_link=can_link,
        shared_entities=shared_entities,
        distance_km=dist_km,
        time_diff_hours=diff_hours,
        reasons=reasons,
    )


def _confidence_label(score: float) -> str:
    if score >= 0.70:
        return "high"
    if score >= 0.45:
        return "medium"
    return "low"


def _effective_time(memory: Memory) -> datetime | None:
    return _ensure_utc(memory.captured_at or memory.created_at)


def _has_reliable_time(memory: Memory) -> bool:
    """False when the only known time is the upload time (never treat that as a real date)."""
    return (memory.metadata_json or {}).get("timestamp_source") != "upload_time"


def meets_event_rules(memories: list[Memory]) -> bool:
    """An event needs enough evidence: several items spread over a real stretch of time."""
    if len(memories) < MIN_EVENT_ITEMS:
        return False
    times = [t for t in (_effective_time(m) for m in memories) if t is not None]
    if len(times) < 2:
        return False
    return (max(times) - min(times)) >= timedelta(minutes=MIN_EVENT_SPAN_MINUTES)


def cluster_by_time_window(
    candidates: list[Memory],
    pair_fn: Callable[[Memory, Memory], PairwiseSignal],
    max_gap_hours: float = MAX_PAIR_GAP_HOURS,
) -> tuple[list[list[int]], dict[tuple[int, int], PairwiseSignal]]:
    """Group memories that link to each other (connected components, same result as
    DBSCAN with min_samples=1) while only comparing pairs captured close in time.

    ``candidates`` must be sorted by capture time. Returns (clusters of indices, pair cache).
    """
    n = len(candidates)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    times = [_effective_time(m) for m in candidates]
    max_gap = timedelta(hours=max_gap_hours)
    pair_cache: dict[tuple[int, int], PairwiseSignal] = {}
    for i in range(n):
        j = i + 1
        while j < n and (times[j] - times[i]) <= max_gap:
            signal = pair_fn(candidates[i], candidates[j])
            pair_cache[(i, j)] = signal
            if signal.can_link:
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[rj] = ri
            j += 1

    groups: dict[int, list[int]] = {}
    for idx in range(n):
        groups.setdefault(find(idx), []).append(idx)
    return list(groups.values()), pair_cache


def split_on_gaps(memories: list[Memory], gap_hours: float = SPLIT_GAP_HOURS) -> list[list[Memory]]:
    """Split a time-sorted group wherever two consecutive items are more than gap_hours apart."""
    ordered = sorted(memories, key=lambda m: _effective_time(m))
    parts: list[list[Memory]] = []
    current: list[Memory] = []
    for m in ordered:
        if current and (_effective_time(m) - _effective_time(current[-1])) > timedelta(hours=gap_hours):
            parts.append(current)
            current = []
        current.append(m)
    if current:
        parts.append(current)
    return parts


def _count_per_memory(memories: list[Memory], key: str) -> Counter[str]:
    """How many different memories really mention each entity (one vote per memory).

    An entity only counts for a memory when it appears in that memory's own text (OCR or note
    text). Entities that came from guesses, such as file names or keyword lists, never count."""
    counts: Counter[str] = Counter()
    for m in memories:
        entities = (m.metadata_json or {}).get("entities") or {}
        seen = {str(v).strip() for v in (entities.get(key) or []) if str(v).strip()}
        for value in seen:
            if entity_in_item_text(value, m):
                counts[value] += 1
    return counts


def _shared_name(memories: list[Memory], key: str, min_items: int = 2) -> str | None:
    """An entity is only trusted when at least ``min_items`` different memories mention it."""
    counts = _count_per_memory(memories, key)
    if not counts:
        return None
    name, n = counts.most_common(1)[0]
    return name if n >= min_items else None


def _part_of_day(hour: int) -> str:
    if 5 <= hour < 12:
        return "Morning"
    if 12 <= hour < 17:
        return "Afternoon"
    if 17 <= hour < 21:
        return "Evening"
    return "Night"


def _derive_event_title(
    memories: list[Memory],
    start_time: datetime | None,
    end_time: datetime | None,
    location: str | None,
) -> tuple[str, str]:
    """Return (title, how_it_was_chosen). Titles only use facts found in the items:
    an event name that at least two different items mention, otherwise the date and place."""
    shared_event = _shared_name(memories, "event_names")
    if shared_event:
        return shared_event, f"Event name '{shared_event}' appears in at least 2 of the items."

    if start_time is None:
        return "Undated memories", "No capture time was available."
    start = start_time
    end = end_time or start_time
    if (start.year, start.month, start.day) == (end.year, end.month, end.day):
        base = (
            f"{_part_of_day(start.hour)} of {start.strftime('%a')} {start.day} "
            f"{calendar.month_abbr[start.month]} {start.year}"
        )
    else:
        base = (
            f"{start.day} {calendar.month_abbr[start.month]} \u2013 "
            f"{end.day} {calendar.month_abbr[end.month]} {end.year}"
        )
    if location:
        base += f" \u00b7 {location}"
    return base, "No event name was found in the items, so the title is their date and place."


def _derive_event_location(memories: list[Memory]) -> str | None:
    """A place name from photo GPS (preferred) or a place that at least two items mention."""
    gps = [(m.latitude, m.longitude) for m in memories if m.latitude is not None and m.longitude is not None]
    if gps:
        lat = sorted(g[0] for g in gps)[len(gps) // 2]
        lon = sorted(g[1] for g in gps)[len(gps) // 2]
        try:
            from app.intelligence.places import place_name

            name = place_name(lat, lon, allow_online=True)
        except Exception:  # noqa: BLE001
            name = None
        if name:
            return name
    return _shared_name(memories, "locations")


def _build_event_summary_and_evidence(
    memories: list[Memory],
    signals: list[PairwiseSignal],
    start_time: datetime | None,
    end_time: datetime | None,
    location: str | None,
    title_note: str = "",
) -> tuple[str, float, list[dict[str, Any]]]:
    """Factual summary (only data found in the items), heuristic confidence, explanation items."""
    try:
        summary = summarize_items(memories)
    except Exception:  # noqa: BLE001
        logger.exception("Falling back to a basic event summary.")
        type_counts = Counter(m.source_type for m in memories)
        summary = "Contains " + ", ".join(f"{n} {t}(s)" for t, n in type_counts.items()) + "."

    evidence: list[dict[str, Any]] = []
    if title_note:
        evidence.append({"signal": "title_source", "detail": title_note, "score": 1.0})

    linked_signals = [s for s in signals if s.can_link] or signals
    if not linked_signals:
        return summary, 0.3, evidence

    avg_weighted = sum(s.weighted_score for s in linked_signals) / len(linked_signals)
    avg_temporal = sum(s.temporal_score for s in linked_signals) / len(linked_signals)
    avg_semantic = sum(s.semantic_score for s in linked_signals) / len(linked_signals)
    avg_entity = sum(s.entity_score for s in linked_signals) / len(linked_signals)
    geo_signals = [s for s in linked_signals if s.distance_km is not None]

    confidence = round(min(0.95, max(0.30, avg_weighted + (0.04 * min(len(memories) - 1, 4)))), 3)

    if avg_temporal >= 0.35:
        evidence.append({
            "signal": "temporal_proximity",
            "detail": "Memories were captured within a close time window.",
            "score": round(avg_temporal, 3),
        })
    if avg_semantic >= 0.30:
        evidence.append({
            "signal": "semantic_similarity",
            "detail": "Extracted text and/or visual embeddings show strong topical similarity.",
            "score": round(avg_semantic, 3),
        })
    shared_all: list[str] = []
    for s in linked_signals:
        for ent in s.shared_entities:
            if ent not in shared_all:
                shared_all.append(ent)
    # Only list shared entities that are provably written in at least 2 of the items.
    shared_all = [e for e in shared_all if sum(1 for m in memories if entity_in_item_text(e, m)) >= 2]
    if shared_all:
        evidence.append({
            "signal": "shared_entities",
            "detail": f"Shared entities/keywords across items: {', '.join(shared_all[:6])}.",
            "score": round(avg_entity, 3),
        })
    if geo_signals:
        avg_geo = sum(s.geo_score for s in geo_signals) / len(geo_signals)
        max_dist = max(s.distance_km or 0.0 for s in geo_signals)
        evidence.append({
            "signal": "geographical_proximity",
            "detail": f"GPS coordinates fall within {max_dist:.2f} km.",
            "score": round(avg_geo, 3),
        })
    if len(evidence) <= 1:
        evidence.append({
            "signal": "combined_similarity",
            "detail": "Grouped using combined multi-signal scoring.",
            "score": confidence,
        })
    return summary, confidence, evidence


def reconstruct_events_for_user(
    db: Session,
    user_id: str,
    force_rebuild: bool = False,
    link_threshold: float = 0.36,
) -> tuple[list[Event], int]:
    """Cluster user's memories into reconstructed events using DBSCAN + cohesion guards."""
    settings = get_settings()

    if force_rebuild:
        db.query(Event).filter(Event.user_id == user_id).delete(synchronize_session=False)
        db.commit()
        locked_memory_ids: set[str] = set()
    else:
        # Remove only AI-generated (unedited) events; preserve user-edited events and their memories
        unedited_events = (
            db.query(Event)
            .filter(Event.user_id == user_id, Event.is_user_edited.is_(False))
            .all()
        )
        for ev in unedited_events:
            db.delete(ev)
        db.commit()

        preserved_links = (
            db.query(EventMemory.memory_id)
            .join(Event, Event.id == EventMemory.event_id)
            .filter(Event.user_id == user_id, Event.is_user_edited.is_(True))
            .all()
        )
        locked_memory_ids = {row[0] for row in preserved_links}

    memories = (
        db.query(Memory)
        .filter(Memory.user_id == user_id, Memory.processing_status == "completed")
        .all()
    )
    # Items whose only known time is the upload time have no real date, so they never form events.
    candidates = [
        m
        for m in memories
        if m.id not in locked_memory_ids and _has_reliable_time(m) and _effective_time(m) is not None
    ]
    candidates.sort(key=lambda m: _effective_time(m))

    if not candidates:
        existing = (
            db.query(Event)
            .options(joinedload(Event.memory_links).joinedload(EventMemory.memory))
            .filter(Event.user_id == user_id)
            .order_by(Event.start_time.desc())
            .all()
        )
        return existing, 0

    clusters, pair_cache = cluster_by_time_window(
        candidates,
        lambda a, b: compute_pairwise_signals(a, b, settings=settings, link_threshold=link_threshold),
    )

    index_of = {m.id: i for i, m in enumerate(candidates)}
    groups: list[list[int]] = []
    for cluster_indices in clusters:
        for part in split_on_gaps([candidates[i] for i in cluster_indices]):
            groups.append([index_of[m.id] for m in part])

    for cluster_indices in groups:
        cluster_memories = [candidates[i] for i in cluster_indices]
        # Not enough evidence for an event (for example a single photo, or a burst of items
        # captured within a few minutes): leave these as ordinary memories on the timeline.
        if not meets_event_rules(cluster_memories):
            continue

        cluster_signals: list[PairwiseSignal] = []
        for a_pos in range(len(cluster_indices)):
            for b_pos in range(a_pos + 1, len(cluster_indices)):
                sig = pair_cache.get((cluster_indices[a_pos], cluster_indices[b_pos]))
                if sig is not None:
                    cluster_signals.append(sig)

        times = [_effective_time(m) for m in cluster_memories]
        start_time = min(times)
        end_time = max(times)

        location = _derive_event_location(cluster_memories)
        title, title_note = _derive_event_title(cluster_memories, start_time, end_time, location)
        summary, confidence, evidence = _build_event_summary_and_evidence(
            cluster_memories, cluster_signals, start_time, end_time, location, title_note
        )

        event = Event(
            user_id=user_id,
            title=title,
            summary=summary,
            start_time=start_time,
            end_time=end_time,
            location=location,
            confidence=confidence,
            confidence_label=_confidence_label(confidence),
            evidence=evidence,
            is_user_edited=False,
        )
        db.add(event)
        db.flush()

        for idx in cluster_indices:
            peer_scores = [
                pair_cache[key].weighted_score
                for other in cluster_indices
                if other != idx and (key := (min(idx, other), max(idx, other))) in pair_cache
            ]
            rel = round(max(peer_scores), 3) if peer_scores else confidence
            db.add(
                EventMemory(
                    event_id=event.id,
                    memory_id=candidates[idx].id,
                    relevance_score=min(1.0, max(0.1, rel)),
                )
            )

    db.commit()

    all_events = (
        db.query(Event)
        .options(joinedload(Event.memory_links).joinedload(EventMemory.memory))
        .filter(Event.user_id == user_id)
        .order_by(Event.start_time.desc(), Event.created_at.desc())
        .all()
    )
    return all_events, len(candidates)

"""Deterministic date/range extraction from natural-language questions.

No LLM and no guessing: every window returned comes from text the user actually wrote.
All datetimes are naive "wall-clock" values (the same convention used for EXIF capture
times in this project), so they compare directly with stored ``captured_at`` values.

Supported phrases (examples):
  * "8th and 10th November", "8, 9 and 10 nov 2025", "8-10 November", "November 8th"
  * "1st and 2nd week of May", "first week of may 2026"  (week n = days 7(n-1)+1 .. 7n,
    the last week runs to the end of the month)
  * "in May", "May 2026", "during november"
  * "2026-11-08", "08/11/2026" (day first)
  * "yesterday", "today", "day before yesterday", "last weekend", "last week",
    "this week", "last month", "this month", "last year", "this year", "in 2025"
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

_MONTH_NAMES = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

_MONTH = (
    r"(?:january|february|march|april|may|june|july|august|september|october|"
    r"november|december|sept|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)"
)
_MONTH_NOT_MAY = (
    r"(?:january|february|march|april|june|july|august|september|october|"
    r"november|december|sept|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)"
)
_DAY = r"\d{1,2}(?:st|nd|rd|th)?"
_SEP = r"(?:\s*(?:,|&|and|or|to|through|till|until|-|\u2013)\s*)"
_RANGE_SEP = re.compile(r"\d(?:st|nd|rd|th)?\s*(?:to|through|till|until|-|\u2013)\s*\d")
_YEAR = r"(?:[,\s]+(20\d{2})\b)?"

_ISO_RE = re.compile(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b")
_DMY_RE = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](20\d{2})\b")

_WEEKNUM = r"(?:\d{1,2}(?:st|nd|rd|th)?|first|second|third|fourth|fifth|last)"
_WEEKS_RE = re.compile(
    rf"\b((?:{_WEEKNUM}{_SEP})*{_WEEKNUM})\s+weeks?\s+(?:of|in)\s+({_MONTH})\b{_YEAR}",
    re.I,
)
_DAYS_BEFORE_MONTH_RE = re.compile(
    rf"\b((?:{_DAY}{_SEP})*{_DAY})\s*(?:of\s+)?({_MONTH})\b{_YEAR}", re.I
)
_MONTH_BEFORE_DAYS_RE = re.compile(
    rf"\b({_MONTH})\s+((?:{_DAY}{_SEP})*{_DAY})\b(?![:\d]){_YEAR}", re.I
)
_MONTH_YEAR_RE = re.compile(rf"\b({_MONTH})\b[,\s]+(20\d{{2}})\b", re.I)
_MONTH_PREP_RE = re.compile(
    rf"\b(?:in|during|of|for|since|from|early|late|mid|end of|start of|beginning of)\s+"
    rf"({_MONTH})\b{_YEAR}",
    re.I,
)
_MONTH_BARE_RE = re.compile(rf"\b({_MONTH_NOT_MAY})\b{_YEAR}", re.I)
_YEAR_ONLY_RE = re.compile(r"\b(?:in|during|of|for|from|throughout)\s+(20\d{2})\b", re.I)

_WORD_WEEKS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "last": -1}


@dataclass
class DateWindow:
    """A half-open interval [start, end) the user asked about."""

    start: datetime
    end: datetime
    label: str
    kind: str = "day"  # day | range | week | month | year
    valid: bool = True
    note: str | None = None
    in_future: bool = False

    @property
    def days(self) -> int:
        return max(0, (self.end - self.start).days)


def _fmt_day(d: datetime) -> str:
    return f"{d.day} {calendar.month_name[d.month]} {d.year}"


def _mask(text: str, match: re.Match) -> str:
    return text[: match.start()] + (" " * (match.end() - match.start())) + text[match.end() :]


def _day_window(year: int, month: int, day: int, now: datetime) -> DateWindow:
    label_probe = f"{day} {calendar.month_name[month]} {year}"
    try:
        start = datetime(year, month, day)
    except ValueError:
        return DateWindow(
            start=datetime(year, month, 1),
            end=datetime(year, month, 1),
            label=label_probe,
            valid=False,
            note="that is not a valid calendar date",
        )
    w = DateWindow(start=start, end=start + timedelta(days=1), label=_fmt_day(start), kind="day")
    w.in_future = start > now
    return w


def _month_window(year: int, month: int, now: datetime, note: str | None = None) -> DateWindow:
    start = datetime(year, month, 1)
    end = datetime(year + 1, 1, 1) if month == 12 else datetime(year, month + 1, 1)
    w = DateWindow(
        start=start,
        end=end,
        label=f"{calendar.month_name[month]} {year}",
        kind="month",
        note=note,
    )
    w.in_future = start > now
    return w


def _resolve_year(explicit: str | None, lower: str, now: datetime) -> int:
    if explicit:
        return int(explicit)
    if re.search(r"\blast\s+year\b", lower):
        return now.year - 1
    return now.year


def _expand_numbers(group: str) -> tuple[list[int], bool]:
    """Return (days, is_contiguous_range). "8th to 12th" -> ([8..12], True)."""
    nums = [int(x) for x in re.findall(r"\d{1,2}", group)]
    if len(nums) == 2 and _RANGE_SEP.search(group) and nums[0] <= nums[1]:
        return list(range(nums[0], nums[1] + 1)), True
    seen: list[int] = []
    for n in nums:
        if n not in seen:
            seen.append(n)
    return seen, False


def _range_window(year: int, month: int, first: int, last: int, now: datetime) -> DateWindow:
    """One window for a run of consecutive days, e.g. 8th to 12th November."""
    try:
        start = datetime(year, month, first)
        end = datetime(year, month, last) + timedelta(days=1)
    except ValueError:
        return DateWindow(
            start=datetime(year, month, 1),
            end=datetime(year, month, 1),
            label=f"{first}\u2013{last} {calendar.month_name[month]} {year}",
            kind="range",
            valid=False,
            note="that is not a valid calendar range",
        )
    w = DateWindow(
        start=start,
        end=end,
        label=f"{first}\u2013{last} {calendar.month_name[month]} {year}",
        kind="range",
    )
    w.in_future = start > now
    return w


def _add_days(windows: list[DateWindow], year: int, month: int, days: list[int], is_range: bool, now: datetime) -> None:
    if is_range and len(days) > 1:
        windows.append(_range_window(year, month, days[0], days[-1], now))
    else:
        for d in days:
            windows.append(_day_window(year, month, d, now))


def _week_numbers(group: str) -> list[int]:
    tokens = re.findall(r"\d{1,2}|first|second|third|fourth|fifth|last", group.lower())
    nums = [(_WORD_WEEKS[t] if t in _WORD_WEEKS else int(t)) for t in tokens]
    if len(nums) == 2 and _RANGE_SEP.search(group) and 0 < nums[0] <= nums[1]:
        return list(range(nums[0], nums[1] + 1))
    out: list[int] = []
    for n in nums:
        if n not in out:
            out.append(n)
    return out


def _week_window(year: int, month: int, week: int, now: datetime) -> DateWindow:
    last_day = calendar.monthrange(year, month)[1]
    mname = calendar.month_name[month]
    if week == -1:
        first, last = 22, last_day
        label = f"last week of {mname} {year} ({first}\u2013{last} {mname})"
    else:
        first, last = (week - 1) * 7 + 1, min(week * 7, last_day)
        if week == 5:
            last = last_day
        label = f"week {week} of {mname} {year} ({first}\u2013{last} {mname})"
        if first > last_day or week < 1 or week > 5:
            return DateWindow(
                start=datetime(year, month, 1),
                end=datetime(year, month, 1),
                label=f"week {week} of {mname} {year}",
                kind="week",
                valid=False,
                note="that week does not exist in that month",
            )
    start = datetime(year, month, first)
    end = datetime(year, month, last) + timedelta(days=1)
    w = DateWindow(start=start, end=end, label=label, kind="week")
    w.in_future = start > now
    return w


def parse_date_windows(question: str, now: datetime | None = None) -> list[DateWindow]:
    """Return every explicit date window mentioned in ``question`` (possibly empty)."""
    ref = (now or datetime.now()).replace(tzinfo=None)
    today = datetime(ref.year, ref.month, ref.day)
    lower = question.lower()
    text = lower
    windows: list[DateWindow] = []

    # --- ISO and day-first numeric dates -------------------------------------------------
    for m in list(_ISO_RE.finditer(text)):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12:
            windows.append(_day_window(y, mo, d, ref))
        text = _mask(text, m)
    for m in list(_DMY_RE.finditer(text)):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12:
            windows.append(_day_window(y, mo, d, ref))
        text = _mask(text, m)

    # --- "1st and 2nd week of May" -------------------------------------------------------
    for m in list(_WEEKS_RE.finditer(text)):
        month = _MONTH_NAMES[m.group(2).lower()]
        year = _resolve_year(m.group(3), lower, ref)
        for wk in _week_numbers(m.group(1)):
            windows.append(_week_window(year, month, wk, ref))
        text = _mask(text, m)

    # --- "8th and 10th November [2025]" --------------------------------------------------
    for m in list(_DAYS_BEFORE_MONTH_RE.finditer(text)):
        month = _MONTH_NAMES[m.group(2).lower()]
        year = _resolve_year(m.group(3), lower, ref)
        days, is_range = _expand_numbers(m.group(1))
        if not days:
            continue
        _add_days(windows, year, month, days, is_range, ref)
        text = _mask(text, m)

    # --- "November 8th and 10th" ---------------------------------------------------------
    for m in list(_MONTH_BEFORE_DAYS_RE.finditer(text)):
        month = _MONTH_NAMES[m.group(1).lower()]
        year = _resolve_year(m.group(3), lower, ref)
        days, is_range = _expand_numbers(m.group(2))
        if not days:
            continue
        _add_days(windows, year, month, days, is_range, ref)
        text = _mask(text, m)

    # --- whole months ("May 2026", "in May", "november") ---------------------------------
    mentions_week = bool(re.search(r"\bweeks?\b", lower))
    note = (
        "I could not read which week(s) you meant, so this covers the whole month"
        if mentions_week
        else None
    )
    for m in list(_MONTH_YEAR_RE.finditer(text)):
        windows.append(_month_window(int(m.group(2)), _MONTH_NAMES[m.group(1).lower()], ref, note))
        text = _mask(text, m)
    for pattern in (_MONTH_PREP_RE, _MONTH_BARE_RE):
        for m in list(pattern.finditer(text)):
            month = _MONTH_NAMES[m.group(1).lower()]
            year = _resolve_year(m.group(2), lower, ref)
            windows.append(_month_window(year, month, ref, note))
            text = _mask(text, m)

    # --- whole year ("in 2025") ----------------------------------------------------------
    for m in list(_YEAR_ONLY_RE.finditer(text)):
        y = int(m.group(1))
        w = DateWindow(datetime(y, 1, 1), datetime(y + 1, 1, 1), str(y), kind="year")
        w.in_future = w.start > ref
        windows.append(w)
        text = _mask(text, m)

    # --- relative phrases ----------------------------------------------------------------
    if re.search(r"\bday before yesterday\b", text):
        d = today - timedelta(days=2)
        windows.append(DateWindow(d, d + timedelta(days=1), f"{_fmt_day(d)} (day before yesterday)"))
        text = text.replace("day before yesterday", " " * len("day before yesterday"))
    if re.search(r"\byesterday\b", text):
        d = today - timedelta(days=1)
        windows.append(DateWindow(d, d + timedelta(days=1), f"{_fmt_day(d)} (yesterday)"))
    if re.search(r"\btoday\b", text):
        windows.append(DateWindow(today, today + timedelta(days=1), f"{_fmt_day(today)} (today)"))
    if re.search(r"\blast\s+weekend\b", text):
        this_sat = today - timedelta(days=(today.weekday() - 5) % 7)
        sat = this_sat - timedelta(days=7) if today.weekday() >= 5 else this_sat
        sun_end = sat + timedelta(days=2)
        windows.append(
            DateWindow(sat, sun_end, f"last weekend ({sat.day}\u2013{(sun_end - timedelta(days=1)).day} {calendar.month_name[sat.month]} {sat.year})", kind="range")
        )
    monday = today - timedelta(days=today.weekday())
    if re.search(r"\blast\s+week\b", text):
        s = monday - timedelta(days=7)
        windows.append(DateWindow(s, monday, f"last week ({_fmt_day(s)} \u2013 {_fmt_day(monday - timedelta(days=1))})", kind="range"))
    if re.search(r"\bthis\s+week\b", text):
        windows.append(
            DateWindow(monday, monday + timedelta(days=7), f"this week ({_fmt_day(monday)} \u2013 {_fmt_day(monday + timedelta(days=6))})", kind="range")
        )
    if re.search(r"\blast\s+month\b", text):
        first_this = datetime(today.year, today.month, 1)
        prev_end = first_this
        prev_start = datetime(first_this.year - 1, 12, 1) if first_this.month == 1 else datetime(first_this.year, first_this.month - 1, 1)
        windows.append(DateWindow(prev_start, prev_end, f"{calendar.month_name[prev_start.month]} {prev_start.year} (last month)", kind="month"))
    if re.search(r"\bthis\s+month\b", text):
        w = _month_window(today.year, today.month, ref)
        w.label += " (this month)"
        windows.append(w)

    # "last year" / "this year" only when nothing more specific was asked
    if not windows:
        if re.search(r"\blast\s+year\b", text):
            y = ref.year - 1
            windows.append(DateWindow(datetime(y, 1, 1), datetime(y + 1, 1, 1), f"{y} (last year)", kind="year"))
        elif re.search(r"\bthis\s+year\b", text):
            y = ref.year
            windows.append(DateWindow(datetime(y, 1, 1), min(datetime(y + 1, 1, 1), today + timedelta(days=1)), f"{y} so far (this year)", kind="year"))

    # de-duplicate, sort, cap
    unique: dict[tuple[datetime, datetime, str], DateWindow] = {}
    for w in windows:
        unique.setdefault((w.start, w.end, w.label), w)
    ordered = sorted(unique.values(), key=lambda w: (w.start, w.end))
    return ordered[:12]

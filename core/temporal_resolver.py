"""
Deterministic temporal resolver (Context Layer v0.1 — Slice S3).

The founder's "grocery bug" (engine side): relative time words in speech
("yesterday", "this morning", "next Tuesday") were stored as literal text and
never resolved to absolute dates, so at recall time the model collapsed tense and
timing — a March note about "going tomorrow" reads, in June, as June's tomorrow.

Split of labor (design PART B.1, SET): the LLM *extracts* the raw relative phrase
(`Classification.time_expression`); THIS module does the date ARITHMETIC. It is
fully DETERMINISTIC — no LLM, no network, no `datetime.now()` — every result is a
pure function of (expression, anchor). The anchor is the message's recording
timestamp (`context_messages.created_at`), so "tomorrow" resolves relative to when
the user actually spoke, not relative to query time.

Public API:
    resolve(expression: str, anchor: date | datetime) -> (valid_from, valid_to) | None

Returns a (valid_from, valid_to) window of timezone-aware datetimes:
  - point/day events span the whole anchor-relative day  [00:00:00, 23:59:59.999999]
  - "this morning/afternoon/evening/tonight" narrow the window within that day
  - range expressions ("last week", "in March") span the whole period
Returns None when no resolvable temporal expression is found (never guess —
the caller leaves valid_from/valid_to NULL).

Library: python-dateutil (already pinned, 2.9.0.post0) for explicit-date parsing
and relative weekday/month arithmetic. Everything else is hand-rolled and exact.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional, Tuple

from dateutil import parser as dateutil_parser
from dateutil.relativedelta import MO, relativedelta

# A resolved window: (valid_from, valid_to). Both inclusive, tz-aware.
Window = Tuple[datetime, datetime]

# ---------------------------------------------------------------------------
# Anchor + day-boundary helpers (all deterministic, anchor-relative)
# ---------------------------------------------------------------------------

_DAY_START = time(0, 0, 0, 0)
_DAY_END = time(23, 59, 59, 999999)

# Coarse parts-of-day for "this morning / afternoon / evening / tonight". These
# narrow the window WITHIN a day; sensible, conventional ranges (not science).
_PART_OF_DAY = {
    "morning": (time(5, 0, 0), time(11, 59, 59, 999999)),
    "afternoon": (time(12, 0, 0), time(16, 59, 59, 999999)),
    "evening": (time(17, 0, 0), time(20, 59, 59, 999999)),
    "night": (time(21, 0, 0), time(23, 59, 59, 999999)),
    "tonight": (time(18, 0, 0), time(23, 59, 59, 999999)),
}

_WEEKDAYS = {
    "monday": 0, "mon": 0,
    "tuesday": 1, "tue": 1, "tues": 1,
    "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3, "thurs": 3,
    "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5,
    "sunday": 6, "sun": 6,
}

# Small word-numbers so "in two days" / "three weeks ago" resolve like their digit
# forms (the LLM may emit either). Kept small + exact — beyond this, use digits.
_WORD_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
}

_MONTHS = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}


def _as_aware_dt(anchor) -> datetime:
    """Normalize a date|datetime anchor to a tz-aware datetime (UTC if naive)."""
    if isinstance(anchor, datetime):
        dt = anchor
    elif isinstance(anchor, date):
        dt = datetime.combine(anchor, _DAY_START)
    else:  # last-ditch: try to parse a string anchor
        dt = dateutil_parser.parse(str(anchor))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _day_window(d: date, tz) -> Window:
    """The full [00:00:00, 23:59:59.999999] window of a single day, tz-aware."""
    start = datetime.combine(d, _DAY_START, tzinfo=tz)
    end = datetime.combine(d, _DAY_END, tzinfo=tz)
    return (start, end)


def _span_window(start_day: date, end_day: date, tz) -> Window:
    """A window spanning [start_day 00:00, end_day 23:59:59.999999], tz-aware."""
    start = datetime.combine(start_day, _DAY_START, tzinfo=tz)
    end = datetime.combine(end_day, _DAY_END, tzinfo=tz)
    return (start, end)


# ---------------------------------------------------------------------------
# resolve — the single entry point
# ---------------------------------------------------------------------------

def resolve(expression: Optional[str], anchor) -> Optional[Window]:
    """Resolve a relative/absolute time expression to an absolute (from, to) window.

    Deterministic: result depends ONLY on (expression, anchor). The anchor is the
    message's recording timestamp; "tomorrow" means the day after the anchor day.

    Returns None when the expression is empty or carries no resolvable temporal
    meaning (the caller then leaves valid_from/valid_to NULL — we never guess).
    """
    if not expression or not str(expression).strip():
        return None

    anchor_dt = _as_aware_dt(anchor)
    tz = anchor_dt.tzinfo
    anchor_day = anchor_dt.date()
    expr = str(expression).strip().lower()
    # Normalize whitespace/punctuation noise for matching.
    expr = re.sub(r"[.,!?;:]+", " ", expr)
    expr = re.sub(r"\s+", " ", expr).strip()

    # Order matters: more specific phrases first.
    for handler in (
        _try_part_of_day,
        _try_simple_relative_day,
        _try_relative_week,
        _try_relative_month,
        _try_in_n_units,
        _try_n_units_ago,
        _try_relative_weekday,
        _try_named_month,
        _try_explicit_date,
    ):
        window = handler(expr, anchor_day, tz)
        if window is not None:
            return window
    return None


# ---------------------------------------------------------------------------
# Handlers (each returns a Window or None). Pure, anchor-relative.
# ---------------------------------------------------------------------------

def _try_part_of_day(expr: str, anchor_day: date, tz) -> Optional[Window]:
    """"this morning/afternoon/evening", "tonight", "yesterday morning", etc.

    A part-of-day narrows the window WITHIN its day. The day is anchor day by
    default, shifted by a leading today/yesterday/tomorrow qualifier if present.
    """
    # "tonight" is its own token (implies today's evening/night).
    if expr == "tonight" or expr == "this night":
        s, e = _PART_OF_DAY["tonight"]
        return (
            datetime.combine(anchor_day, s, tzinfo=tz),
            datetime.combine(anchor_day, e, tzinfo=tz),
        )

    m = re.match(
        r"^(this |yesterday |tomorrow |last night|tonight)?\s*"
        r"(morning|afternoon|evening|night)$",
        expr,
    )
    if not m:
        # "last night" alone
        if expr == "last night":
            day = anchor_day - timedelta(days=1)
            s, e = _PART_OF_DAY["night"]
            return (
                datetime.combine(day, s, tzinfo=tz),
                datetime.combine(day, e, tzinfo=tz),
            )
        return None

    qualifier = (m.group(1) or "this").strip()
    part = m.group(2)
    if qualifier == "yesterday":
        day = anchor_day - timedelta(days=1)
    elif qualifier == "tomorrow":
        day = anchor_day + timedelta(days=1)
    else:  # "this" / empty
        day = anchor_day
    s, e = _PART_OF_DAY[part]
    return (
        datetime.combine(day, s, tzinfo=tz),
        datetime.combine(day, e, tzinfo=tz),
    )


def _try_simple_relative_day(expr: str, anchor_day: date, tz) -> Optional[Window]:
    """today / tonight-as-day / yesterday / tomorrow / day before/after."""
    mapping = {
        "today": 0,
        "this morning": 0,  # safety net; part-of-day handler usually catches these
        "yesterday": -1,
        "tomorrow": 1,
        "the day after tomorrow": 2,
        "day after tomorrow": 2,
        "the day before yesterday": -2,
        "day before yesterday": -2,
    }
    if expr in mapping:
        return _day_window(anchor_day + timedelta(days=mapping[expr]), tz)
    return None


def _try_relative_week(expr: str, anchor_day: date, tz) -> Optional[Window]:
    """this week / last week / next week → Monday..Sunday span of that week."""
    deltas = {"this week": 0, "last week": -1, "next week": 1}
    if expr not in deltas:
        return None
    # Monday of the anchor's week.
    monday = anchor_day - timedelta(days=anchor_day.weekday())
    monday = monday + timedelta(weeks=deltas[expr])
    sunday = monday + timedelta(days=6)
    return _span_window(monday, sunday, tz)


def _try_relative_month(expr: str, anchor_day: date, tz) -> Optional[Window]:
    """this month / last month / next month → full-month span."""
    deltas = {"this month": 0, "last month": -1, "next month": 1}
    if expr not in deltas:
        return None
    first = (anchor_day.replace(day=1) + relativedelta(months=deltas[expr]))
    last_day = calendar.monthrange(first.year, first.month)[1]
    return _span_window(first, first.replace(day=last_day), tz)


def _parse_count(token: str) -> Optional[int]:
    """"a"/"an" → 1; a digit string → int; a small word-number → int; else None."""
    if token in ("a", "an"):
        return 1
    if token in _WORD_NUMBERS:
        return _WORD_NUMBERS[token]
    if token.isdigit():
        return int(token)
    return None


def _try_in_n_units(expr: str, anchor_day: date, tz) -> Optional[Window]:
    """"in N days/weeks/months" (and "in a/two/... day/week/month") → forward window."""
    m = re.match(r"^in (\w+) (day|days|week|weeks|month|months)$", expr)
    if not m:
        return None
    n = _parse_count(m.group(1))
    if n is None:
        return None
    unit = m.group(2)
    if unit.startswith("day"):
        target = anchor_day + timedelta(days=n)
        return _day_window(target, tz)
    if unit.startswith("week"):
        target = anchor_day + timedelta(weeks=n)
        return _day_window(target, tz)
    # months
    target = anchor_day + relativedelta(months=n)
    return _day_window(target, tz)


def _try_n_units_ago(expr: str, anchor_day: date, tz) -> Optional[Window]:
    """"N days/weeks/months ago" (and "a/two/... day/week/month ago") → backward window."""
    m = re.match(r"^(\w+) (day|days|week|weeks|month|months) ago$", expr)
    if not m:
        return None
    n = _parse_count(m.group(1))
    if n is None:
        return None
    unit = m.group(2)
    if unit.startswith("day"):
        return _day_window(anchor_day - timedelta(days=n), tz)
    if unit.startswith("week"):
        return _day_window(anchor_day - timedelta(weeks=n), tz)
    return _day_window(anchor_day - relativedelta(months=n), tz)


def _try_relative_weekday(expr: str, anchor_day: date, tz) -> Optional[Window]:
    """Named weekday, optionally qualified: "Tuesday", "next Friday", "last Monday".

    Bare weekday → the NEAREST sensible occurrence: the upcoming one (anchor day
    itself counts as "this" only when qualified). "last X" → most recent past;
    "next X" → next future; "this X" → the X within the anchor's current week.
    """
    m = re.match(r"^(this |last |next |coming |past )?(\w+)$", expr)
    if not m:
        return None
    qualifier = (m.group(1) or "").strip()
    name = m.group(2)
    if name not in _WEEKDAYS:
        return None
    target_wd = _WEEKDAYS[name]
    anchor_wd = anchor_day.weekday()

    if qualifier in ("next", "coming"):
        # The next future occurrence strictly after the anchor day.
        days_ahead = (target_wd - anchor_wd) % 7
        days_ahead = days_ahead or 7
        return _day_window(anchor_day + timedelta(days=days_ahead), tz)
    if qualifier in ("last", "past"):
        # The most recent past occurrence strictly before the anchor day.
        days_back = (anchor_wd - target_wd) % 7
        days_back = days_back or 7
        return _day_window(anchor_day - timedelta(days=days_back), tz)
    if qualifier == "this":
        # The weekday within the anchor's current (Mon-anchored) week.
        monday = anchor_day - timedelta(days=anchor_wd)
        return _day_window(monday + timedelta(days=target_wd), tz)

    # Bare weekday → nearest sensible = the upcoming occurrence (today counts).
    days_ahead = (target_wd - anchor_wd) % 7
    return _day_window(anchor_day + timedelta(days=days_ahead), tz)


def _try_named_month(expr: str, anchor_day: date, tz) -> Optional[Window]:
    """"in March" / "March" (no day) → the full month, nearest sensible year.

    Picks the year so the month is the closest occurrence to the anchor: if the
    named month has already fully passed this year, it stays this year (recent
    past); we do NOT jump to next year for a bare month name (conservative — most
    "in March" references in speech are the current year's March).
    """
    m = re.match(r"^(in |during |back in )?([a-z]+)$", expr)
    if not m:
        return None
    name = m.group(2)
    if name not in _MONTHS:
        return None
    month = _MONTHS[name]
    year = anchor_day.year
    first = date(year, month, 1)
    last_day = calendar.monthrange(year, month)[1]
    return _span_window(first, first.replace(day=last_day), tz)


def _try_explicit_date(expr: str, anchor_day: date, tz) -> Optional[Window]:
    """Explicit dates via dateutil ("June 3", "2026-03-14", "3rd of March", "Mar 14 2025").

    Anchors the default (for missing components like year) to the anchor day so a
    bare "June 3" resolves in the anchor's year. A pure month name or a bare number
    is rejected here (handled / intentionally ignored elsewhere) to avoid dateutil
    over-eagerly turning "5" into a day-of-month.
    """
    # Guard against dateutil's over-eager parses: require at least one alpha month
    # token OR a date-like separator, so a stray bare integer is not "parsed".
    has_month_word = any(mon in expr for mon in _MONTHS)
    has_date_sep = bool(re.search(r"\d[\-/.]\d", expr)) or bool(
        re.search(r"\d{1,2}\s+\w+", expr)
    ) or bool(re.search(r"\w+\s+\d{1,2}", expr))
    if not (has_month_word or has_date_sep):
        return None
    default = datetime.combine(anchor_day, _DAY_START, tzinfo=tz)
    try:
        parsed = dateutil_parser.parse(expr, default=default, fuzzy=True)
    except (ValueError, OverflowError, TypeError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=tz)
    # Point/day event → the full day window (we do not over-trust a parsed time).
    return _day_window(parsed.date(), tz)

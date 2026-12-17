"""
Unit tests for the deterministic temporal resolver (core/temporal_resolver.py).

Context Layer v0.1 — Slice S3. The resolver does the DATE MATH for the follow-up
engine: it turns a raw relative phrase ("tomorrow", "this morning", "last Tuesday")
into an absolute (valid_from, valid_to) window, anchored to the turn's recording
time. Fully deterministic — every assertion pins a fixed anchor and checks the
exact window, with NO dependency on the wall clock.

Anchor used throughout: Wednesday 2026-06-24 14:30 UTC (a mid-week afternoon, so
"this week" / weekday math is unambiguous).

Run: python -m pytest tests/test_temporal_resolver.py -q
"""

import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from core.temporal_resolver import resolve  # noqa: E402

# Wednesday, June 24 2026, 14:30 UTC.
ANCHOR = datetime(2026, 6, 24, 14, 30, 0, tzinfo=timezone.utc)


def _d(window):
    """(from.date(), to.date()) for terse day-level assertions."""
    return (window[0].date(), window[1].date())


# ===========================================================================
# None / unresolvable → None (never guess)
# ===========================================================================

class TestUnresolvable:
    @pytest.mark.parametrize("expr", [None, "", "   ", "sometime", "at some point",
                                       "later", "soon", "eventually", "banana", "5"])
    def test_returns_none(self, expr):
        assert resolve(expr, ANCHOR) is None


# ===========================================================================
# Simple relative days — point events span the whole day
# ===========================================================================

class TestRelativeDays:
    def test_today(self):
        w = resolve("today", ANCHOR)
        assert _d(w) == (date(2026, 6, 24), date(2026, 6, 24))
        # point/day event → full-day window, from==day-start, to==day-end.
        assert w[0].hour == 0 and w[0].minute == 0
        assert w[1].hour == 23 and w[1].minute == 59

    def test_yesterday(self):
        assert _d(resolve("yesterday", ANCHOR)) == (date(2026, 6, 23), date(2026, 6, 23))

    def test_tomorrow(self):
        assert _d(resolve("tomorrow", ANCHOR)) == (date(2026, 6, 25), date(2026, 6, 25))

    def test_day_after_tomorrow(self):
        assert _d(resolve("the day after tomorrow", ANCHOR)) == (
            date(2026, 6, 26), date(2026, 6, 26))

    def test_day_before_yesterday(self):
        assert _d(resolve("day before yesterday", ANCHOR)) == (
            date(2026, 6, 22), date(2026, 6, 22))

    def test_case_insensitive_and_trailing_punct(self):
        assert _d(resolve("Tomorrow.", ANCHOR)) == (date(2026, 6, 25), date(2026, 6, 25))


# ===========================================================================
# Parts of day — narrowed window within a day
# ===========================================================================

class TestPartsOfDay:
    def test_this_morning_narrows(self):
        w = resolve("this morning", ANCHOR)
        assert _d(w) == (date(2026, 6, 24), date(2026, 6, 24))
        assert w[0].hour == 5            # morning starts at 05:00
        assert w[1].hour == 11           # ends before noon

    def test_tonight_is_today_evening(self):
        w = resolve("tonight", ANCHOR)
        assert w[0].date() == date(2026, 6, 24)
        assert w[0].hour == 18           # tonight starts in the evening
        assert w[1].hour == 23

    def test_yesterday_morning(self):
        w = resolve("yesterday morning", ANCHOR)
        assert w[0].date() == date(2026, 6, 23)
        assert w[0].hour == 5

    def test_last_night(self):
        w = resolve("last night", ANCHOR)
        assert w[0].date() == date(2026, 6, 23)
        assert w[0].hour == 21


# ===========================================================================
# Weeks / months — range expressions span the whole period
# ===========================================================================

class TestWeeksAndMonths:
    def test_this_week_is_mon_to_sun(self):
        # Anchor is Wed 6/24 → week is Mon 6/22 .. Sun 6/28.
        assert _d(resolve("this week", ANCHOR)) == (date(2026, 6, 22), date(2026, 6, 28))

    def test_last_week(self):
        assert _d(resolve("last week", ANCHOR)) == (date(2026, 6, 15), date(2026, 6, 21))

    def test_next_week(self):
        assert _d(resolve("next week", ANCHOR)) == (date(2026, 6, 29), date(2026, 7, 5))

    def test_this_month_full_span(self):
        assert _d(resolve("this month", ANCHOR)) == (date(2026, 6, 1), date(2026, 6, 30))

    def test_last_month(self):
        assert _d(resolve("last month", ANCHOR)) == (date(2026, 5, 1), date(2026, 5, 31))

    def test_next_month(self):
        assert _d(resolve("next month", ANCHOR)) == (date(2026, 7, 1), date(2026, 7, 31))


# ===========================================================================
# Named weekdays — nearest sensible occurrence + qualifiers
# ===========================================================================

class TestNamedWeekdays:
    def test_bare_weekday_is_upcoming(self):
        # Anchor Wed → next Friday (6/26) is the upcoming Friday.
        assert _d(resolve("Friday", ANCHOR)) == (date(2026, 6, 26), date(2026, 6, 26))

    def test_next_weekday(self):
        # "next Wednesday" from Wed 6/24 → the following Wed 7/1 (strictly future).
        assert _d(resolve("next Wednesday", ANCHOR)) == (date(2026, 7, 1), date(2026, 7, 1))

    def test_last_weekday(self):
        # "last Tuesday" from Wed 6/24 → Tue 6/23 (most recent past).
        assert _d(resolve("last Tuesday", ANCHOR)) == (date(2026, 6, 23), date(2026, 6, 23))

    def test_this_weekday_within_week(self):
        # "this Monday" → Monday of the anchor's week (6/22).
        assert _d(resolve("this Monday", ANCHOR)) == (date(2026, 6, 22), date(2026, 6, 22))


# ===========================================================================
# in N units / N units ago
# ===========================================================================

class TestInNUnits:
    def test_in_two_days(self):
        # Both the word-number and the digit form resolve to the same window.
        assert _d(resolve("in two days", ANCHOR)) == (date(2026, 6, 26), date(2026, 6, 26))
        assert _d(resolve("in 2 days", ANCHOR)) == (date(2026, 6, 26), date(2026, 6, 26))

    def test_in_a_week(self):
        assert _d(resolve("in a week", ANCHOR)) == (date(2026, 7, 1), date(2026, 7, 1))

    def test_three_days_ago(self):
        assert _d(resolve("3 days ago", ANCHOR)) == (date(2026, 6, 21), date(2026, 6, 21))

    def test_a_month_ago(self):
        assert _d(resolve("a month ago", ANCHOR)) == (date(2026, 5, 24), date(2026, 5, 24))


# ===========================================================================
# Named month + explicit dates
# ===========================================================================

class TestExplicitDates:
    def test_named_month_in_march(self):
        assert _d(resolve("in March", ANCHOR)) == (date(2026, 3, 1), date(2026, 3, 31))

    def test_explicit_date_june_3(self):
        # "June 3" resolves in the anchor's year, full-day window.
        assert _d(resolve("June 3", ANCHOR)) == (date(2026, 6, 3), date(2026, 6, 3))

    def test_explicit_iso_date(self):
        assert _d(resolve("2025-03-14", ANCHOR)) == (date(2025, 3, 14), date(2025, 3, 14))

    def test_explicit_date_with_year(self):
        assert _d(resolve("March 14 2024", ANCHOR)) == (date(2024, 3, 14), date(2024, 3, 14))


# ===========================================================================
# Determinism + anchor sensitivity
# ===========================================================================

class TestDeterminism:
    def test_same_inputs_same_output(self):
        assert resolve("tomorrow", ANCHOR) == resolve("tomorrow", ANCHOR)

    def test_anchor_relative_not_wall_clock(self):
        # A different anchor shifts "tomorrow" — proves it is anchor-relative.
        other = datetime(2020, 1, 1, 9, 0, tzinfo=timezone.utc)
        assert _d(resolve("tomorrow", other)) == (date(2020, 1, 2), date(2020, 1, 2))

    def test_accepts_date_anchor(self):
        # A bare date (no time) anchor also works.
        assert _d(resolve("yesterday", date(2026, 6, 24))) == (
            date(2026, 6, 23), date(2026, 6, 23))

    def test_naive_anchor_treated_as_utc(self):
        naive = datetime(2026, 6, 24, 14, 30)  # no tzinfo
        w = resolve("today", naive)
        assert w[0].tzinfo is not None  # output is always tz-aware

"""
Unit tests for the §6 time-based resurfacing MVP (rich_moments.resurface_recent).

Fully offline: a tiny fake supabase (returns the store's rows per table, ignoring
filters — enough to exercise the evaluator's control flow), and the cohort gate
patched. Verifies: treatment-only gating, per-week dedup, empty-window, the push
dict shape, and the push-anchored D2 aggregation.

Run: python -m pytest tests/jobs/test_resurface_recent.py -q
"""

import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pytest  # noqa: E402

from core.jobs import rich_moments  # noqa: E402
from core.jobs.analytics_aggregator import _compute_resurface_push_d2  # noqa: E402
from api.services.experiments import (  # noqa: E402
    _deterministic_cohort,
    get_or_assign_cohort_sync,
    COHORT_CONTROL,
    COHORT_TREATMENT,
)


# ── tiny fake supabase (returns store rows per table; filters are no-ops) ─────
class _Resp:
    def __init__(self, data=None, count=None):
        self.data = data if data is not None else []
        self.count = count


class _Query:
    def __init__(self, table, store):
        self.table, self.store, self._count = table, store, None

    def select(self, *_a, count=None, **_k):
        self._count = count
        return self

    def eq(self, *_a): return self
    def gte(self, *_a): return self
    def lte(self, *_a): return self
    def lt(self, *_a): return self
    def is_(self, *_a): return self
    @property
    def not_(self): return self
    def order(self, *_a, **_k): return self
    def limit(self, *_a): return self
    def in_(self, *_a): return self

    def execute(self):
        rows = self.store.get(self.table, [])
        return _Resp(data=rows, count=(len(rows) if self._count == "exact" else None))


class FakeSupabase:
    def __init__(self, store):
        self.store = store

    def table(self, name):
        return _Query(name, self.store)


def _node(days_ago=7, nid="n1"):
    return {"id": nid, "created_at": (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()}


# ===========================================================================
# _eval_resurface_recent — the evaluator
# ===========================================================================
class TestEvalResurfaceRecent:
    def test_treatment_with_recent_note_returns_moment(self):
        db = FakeSupabase({"notification_log": [], "knowledge_nodes": [_node()]})
        with patch("api.services.experiments.get_or_assign_cohort_sync", return_value=COHORT_TREATMENT):
            moment = rich_moments._eval_resurface_recent(db, "u1")
        assert moment is not None
        assert moment["type"] == "resurface_recent"
        assert moment["data"]["route"] == "NodeDetail"
        assert moment["data"]["node_id"] == "n1"
        # metadata only — copy never quotes the note
        assert "week" in moment["body"].lower()

    def test_control_arm_returns_none(self):
        db = FakeSupabase({"notification_log": [], "knowledge_nodes": [_node()]})
        with patch("api.services.experiments.get_or_assign_cohort_sync", return_value=COHORT_CONTROL):
            assert rich_moments._eval_resurface_recent(db, "u1") is None

    def test_dedup_recent_resurface_returns_none(self):
        # A resurface_recent was already sent in the last 7 days → skip.
        db = FakeSupabase({"notification_log": [{"id": "x"}], "knowledge_nodes": [_node()]})
        with patch("api.services.experiments.get_or_assign_cohort_sync", return_value=COHORT_TREATMENT):
            assert rich_moments._eval_resurface_recent(db, "u1") is None

    def test_no_note_in_window_returns_none(self):
        db = FakeSupabase({"notification_log": [], "knowledge_nodes": []})
        with patch("api.services.experiments.get_or_assign_cohort_sync", return_value=COHORT_TREATMENT):
            assert rich_moments._eval_resurface_recent(db, "u1") is None

    def test_registered_in_scaffold(self):
        assert "resurface_recent" in rich_moments.RICH_MOMENT_TYPES
        assert "resurface_recent" in rich_moments._EVALUATORS
        # priority: below the rare anniversary, above the generic nudges
        p = rich_moments.PRIORITY
        assert p.index("resurface_recent") > p.index("on_this_day")
        assert p.index("resurface_recent") < p.index("thinking_of_you")


# ===========================================================================
# cohort gate — deterministic + fail-open
# ===========================================================================
class TestCohortGate:
    def test_deterministic_stable(self):
        a = _deterministic_cohort("user-abc", "resurface_recent_v0")
        b = _deterministic_cohort("user-abc", "resurface_recent_v0")
        assert a == b and a in (COHORT_TREATMENT, COHORT_CONTROL)

    def test_sync_fails_open_to_control(self):
        with patch("api.services.experiments._read_existing_cohort", side_effect=RuntimeError("db down")):
            assert get_or_assign_cohort_sync("u1", "resurface_recent_v0") == COHORT_CONTROL

    def test_sync_empty_user_is_control(self):
        assert get_or_assign_cohort_sync("", "resurface_recent_v0") == COHORT_CONTROL


# ===========================================================================
# push-anchored D2 aggregation
# ===========================================================================
class TestResurfacePushD2:
    def test_next_day_return_rate(self):
        target = date(2026, 7, 1)
        db = FakeSupabase({
            "notification_log": [{"user_id": "u1"}, {"user_id": "u2"}],
            # u1 returned the next day; u2 never came back
            "users": [
                {"id": "u1", "last_login_at": "2026-07-03T09:00:00+00:00"},
                {"id": "u2", "last_login_at": None},
            ],
        })
        out = _compute_resurface_push_d2(db, target)
        assert out["sent"] == 2
        assert out["returned_next_day"] == 1
        assert out["rate"] == 0.5

    def test_no_sends_is_zero(self):
        out = _compute_resurface_push_d2(FakeSupabase({"notification_log": [], "users": []}), date(2026, 7, 1))
        assert out == {"sent": 0, "returned_next_day": 0, "rate": 0.0}

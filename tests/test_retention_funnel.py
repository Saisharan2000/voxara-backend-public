"""
Unit tests for CP3 retention instrumentation — `_compute_retention_and_funnel`.

Pure-logic tests with a fake Supabase client (no live DB), so the D1/D7/D30
retention math + DAU + capture→return funnel are verified deterministically.

CONTENT-FREE guarantee (Privacy Matrix Row 29): the function only ever touches
behavioral metadata — users.created_at, users.last_login_at, and the
usage_events event TYPE 'first_run_activated'. These tests assert exactly that
surface (the fake DB exposes nothing else), so a regression that tried to read
note content would have nowhere to read it from.
"""

from datetime import date

from core.jobs.analytics_aggregator import _compute_retention_and_funnel


# --- Fake Supabase client (chained query API) --------------------------------

class _Resp:
    def __init__(self, data=None, count=None):
        self.data = data
        self.count = count


class _FakeQuery:
    def __init__(self, table, store):
        self._table = table
        self._store = store
        self._count = False
        self._gte = {}
        self._eq = {}
        self._in = None
        self._range = None

    def select(self, *args, count=None):
        self._count = count == "exact"
        return self

    def gte(self, col, val):
        self._gte[col] = val
        return self

    def eq(self, col, val):
        self._eq[col] = val
        return self

    def in_(self, col, vals):
        self._in = (col, vals)
        return self

    def range(self, a, b):
        self._range = (a, b)
        return self

    def execute(self):
        if self._table == "users":
            users = self._store["users"]
            # DAU: count of users with last_login_at >= today_start
            if self._count and "last_login_at" in self._gte:
                thr = self._gte["last_login_at"]
                n = sum(1 for u in users if (u.get("last_login_at") or "") >= thr)
                return _Resp(count=n)
            # last_login_at for a chunk of ids (funnel)
            if self._in and self._in[0] == "id":
                ids = set(self._in[1])
                rows = [
                    {"id": u["id"], "last_login_at": u.get("last_login_at")}
                    for u in users if u["id"] in ids
                ]
                return _Resp(data=rows)
            # paginated (created_at, last_login_at) scan (retention)
            if self._range is not None:
                a, b = self._range
                page = users[a : b + 1]
                return _Resp(data=[
                    {"created_at": u.get("created_at"), "last_login_at": u.get("last_login_at")}
                    for u in page
                ])
            return _Resp(data=list(users))
        if self._table == "usage_events":
            if self._eq.get("event_type") == "first_run_activated":
                return _Resp(data=list(self._store["activations"]))
            return _Resp(data=[])
        return _Resp(data=[], count=0)


class _FakeDB:
    def __init__(self, users, activations):
        self._store = {"users": users, "activations": activations}

    def table(self, name):
        return _FakeQuery(name, self._store)


def test_retention_and_funnel_math():
    """D1/D7/D30 retention, DAU, and capture→return funnel on a controlled dataset."""
    target = date(2026, 6, 29)
    users = [
        # u1: signed up 1 day ago, active today → D1 eligible+retained.
        {"id": "u1", "created_at": "2026-06-28T09:00:00Z", "last_login_at": "2026-06-29T10:00:00Z"},
        # u2: 9 days ago, active today → D1+D7 eligible, both retained.
        {"id": "u2", "created_at": "2026-06-20T09:00:00Z", "last_login_at": "2026-06-29T11:00:00Z"},
        # u3: 40 days ago, only ever logged in the next day → D1 retained, D7/D30 NOT.
        {"id": "u3", "created_at": "2026-05-20T09:00:00Z", "last_login_at": "2026-05-21T09:00:00Z"},
        # u4: signed up today → eligible for nothing yet.
        {"id": "u4", "created_at": "2026-06-29T08:00:00Z", "last_login_at": "2026-06-29T08:30:00Z"},
    ]
    activations = [
        {"user_id": "u1", "created_at": "2026-06-28T09:05:00Z"},
        {"user_id": "u2", "created_at": "2026-06-20T09:05:00Z"},
        {"user_id": "u3", "created_at": "2026-05-20T09:05:00Z"},
        {"user_id": "u4", "created_at": "2026-06-29T08:05:00Z"},  # activated today, no later login
    ]
    db = _FakeDB(users, activations)

    m = _compute_retention_and_funnel(db, target)

    # DAU = users active today (u1, u2, u4); u3 last active 05-21.
    assert m["dau"] == 3

    # D1: eligible u1,u2,u3 (3); all retained → 1.0
    assert m["retention"]["d1"] == {"eligible": 3, "retained": 3, "rate": 1.0}
    # D7: eligible u2,u3 (2); only u2 retained → 0.5
    assert m["retention"]["d7"] == {"eligible": 2, "retained": 1, "rate": 0.5}
    # D30: eligible u3 (1); not retained → 0.0
    assert m["retention"]["d30"] == {"eligible": 1, "retained": 0, "rate": 0.0}

    # Funnel: captured 4; returned u1,u2,u3 (logged in a later day); u4 same-day only.
    assert m["capture_to_return"] == {"captured": 4, "returned": 3, "rate": 0.75}


def test_retention_empty_dataset():
    """No users / no activations → zeroed metrics, never a divide-by-zero."""
    db = _FakeDB(users=[], activations=[])
    m = _compute_retention_and_funnel(db, date(2026, 6, 29))
    assert m["dau"] == 0
    for h in ("d1", "d7", "d30"):
        assert m["retention"][h] == {"eligible": 0, "retained": 0, "rate": 0.0}
    assert m["capture_to_return"] == {"captured": 0, "returned": 0, "rate": 0.0}

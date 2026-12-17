"""
Tests for the plan node-limit enforcement in knowledge extraction.

Recording -> knowledge extraction previously bypassed the node cap. It now inserts
up to the cap and reports how many were skipped (the caller sends a 'limit reached'
push). Unlimited plans (Power) are never capped; lookup/count errors fail OPEN.
"""

from unittest.mock import patch
import pytest

from api.services import knowledge_extraction_service as svc


class _Resp:
    def __init__(self, data=None, count=None):
        self.data = data
        self.count = count


class _UsersQuery:
    def __init__(self, plan_id):
        self.plan_id = plan_id

    def select(self, *a, **k):
        return self

    def eq(self, *a, **k):
        return self

    def maybe_single(self):
        return self

    def execute(self):
        return _Resp(data={"plan_id": self.plan_id})


class _NodesQuery:
    def __init__(self, store):
        self.store = store
        self._count_mode = False
        self._insert = False

    def select(self, *a, **k):
        if k.get("count") == "exact":
            self._count_mode = True
        return self

    def eq(self, *a, **k):
        return self

    def insert(self, row):
        self._insert = True
        self._row = row
        return self

    def execute(self):
        if self._insert:
            self.store["inserted"].append(self._row)
            return _Resp(data=[{"id": "new"}])
        if self._count_mode:
            return _Resp(count=self.store["current"])
        return _Resp(data=[])


class _Client:
    def __init__(self, plan_id, current):
        self.plan_id = plan_id
        self.store = {"inserted": [], "current": current}

    def table(self, name):
        return _UsersQuery(self.plan_id) if name == "users" else _NodesQuery(self.store)


class _Embed:
    def generate_embedding(self, text):
        return [0.0] * 384


def _nodes(n):
    return [{"content": f"fact {i}", "node_type": "fact"} for i in range(n)]


async def _run(cap, current, n_nodes):
    """Exercise the insert-up-to-cap / skip-beyond MECHANISM with an EXPLICIT cap,
    decoupled from the plan config (plan values are asserted separately below)."""
    client = _Client("free", current)

    async def _fake_run_sync(fn):
        return fn()

    with patch.object(svc, "_max_nodes_for_user", return_value=cap), \
         patch("core.database.connection.get_supabase_client", return_value=client), \
         patch("api.services.embedding_service.get_embedding_service", return_value=_Embed()), \
         patch("core.database.async_utils.run_sync", _fake_run_sync):
        inserted, skipped = await svc._insert_knowledge_nodes(
            _nodes(n_nodes), "tx-1", "user-1", encryption_key=None,
        )
    return inserted, skipped, client.store["inserted"]


async def test_unlimited_cap_inserts_all():
    inserted, skipped, rows = await _run(cap=None, current=500, n_nodes=3)
    assert inserted == 3 and skipped == 0
    assert len(rows) == 3


async def test_partial_cap_inserts_remaining_only():
    # cap=25, already at 24 → only 1 of 3 fits, 2 skipped.
    inserted, skipped, rows = await _run(cap=25, current=24, n_nodes=3)
    assert inserted == 1 and skipped == 2
    assert len(rows) == 1


async def test_at_cap_inserts_none():
    inserted, skipped, rows = await _run(cap=25, current=25, n_nodes=2)
    assert inserted == 0 and skipped == 2
    assert rows == []


async def test_under_cap_inserts_all():
    inserted, skipped, rows = await _run(cap=25, current=0, n_nodes=2)
    assert inserted == 2 and skipped == 0


def test_free_plan_node_cap_is_effectively_unlimited():
    """Free-for-all guard: the Free plan node cap is a very high safety ceiling (was
    25 under old tiering). Locks the decision so a future edit can't silently
    reintroduce a low, promise-breaking cap. Notes are unlimited regardless."""
    from api.entitlements.plan_resolver import PLANS
    from api.entitlements.models import PlanId
    assert PLANS[PlanId.FREE].features.max_nodes == 10000


async def test_lookup_failure_fails_open():
    # If the plan lookup errors, never block knowledge — insert everything.
    with patch.object(svc, "_max_nodes_for_user", return_value=None):
        inserted, skipped = await _run_no_patch_max("free", current=999, n_nodes=2)
    assert inserted == 2 and skipped == 0


async def _run_no_patch_max(plan_id, current, n_nodes):
    client = _Client(plan_id, current)

    async def _fake_run_sync(fn):
        return fn()

    with patch("core.database.connection.get_supabase_client", return_value=client), \
         patch("api.services.embedding_service.get_embedding_service", return_value=_Embed()), \
         patch("core.database.async_utils.run_sync", _fake_run_sync):
        return await svc._insert_knowledge_nodes(
            _nodes(n_nodes), "tx-1", "user-1", encryption_key=None,
        )

"""
Context Layer v0.1 — S4 delete/retention tests (account purge + per-note purge).

Two privacy-gate behaviors, both offline (no DB / network):

  1. Account purge (api/routers/users.py delete_me / _do_delete_all) deletes a
     NAMED table list (NOT FK cascade). This test confirms the context_* tables
     (+ experiment_assignments + mailing_list_subscribers) are now ON that list,
     so account deletion actually purges them, in an FK-safe order
     (edges → nodes → messages).

  2. Per-note purge (api/routers/delete.py _purge_linked_context) removes the
     context rows linked to a knowledge note before the note is hard-deleted, so
     no orphaned context survives the note (the FK ON DELETE SET NULL would
     otherwise leave the derived node/messages behind).

Run: python -m pytest tests/test_context_delete_retention.py -q
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

for _mod in ["boto3", "botocore", "botocore.exceptions"]:
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

import pytest  # noqa: E402


# ===========================================================================
# 1. Account purge — context_* tables are on the named delete list
# ===========================================================================

class _RecordingChain:
    """Records .delete()/.update() targets per table; supports the chains used."""

    def __init__(self, table, recorder):
        self._table = table
        self._rec = recorder
        self._action = None

    def select(self, *a, **k):
        return self

    def delete(self):
        self._action = "delete"
        return self

    def update(self, *a, **k):
        self._action = "update"
        return self

    def eq(self, *a, **k):
        return self

    def maybe_single(self):
        return self

    def execute(self):
        if self._action == "delete":
            self._rec["deleted"].append(self._table)
        elif self._action == "update":
            self._rec["updated"].append(self._table)
        # users lookup returns the internal id; everything else returns empty.
        if self._table == "users" and self._action is None:
            return MagicMock(data={"id": self._rec["internal_id"]})
        return MagicMock(data=[])


class _RecordingSupabase:
    def __init__(self, internal_id):
        self.rec = {"deleted": [], "updated": [], "internal_id": internal_id}
        self.auth = MagicMock()

    def table(self, name):
        return _RecordingChain(name, self.rec)


@pytest.mark.asyncio
async def test_account_purge_includes_context_tables():
    from api.routers import users as users_router

    internal_id = str(uuid4())
    auth_uid = uuid4()
    fake = _RecordingSupabase(internal_id)

    with (
        patch.object(users_router, "get_supabase_admin", return_value=fake),
        patch.object(users_router, "S3Service") as s3_cls,
    ):
        s3_cls.return_value.list_user_files.return_value = []
        await users_router.delete_me(user_id=auth_uid)

    deleted = set(fake.rec["deleted"])
    # The S4 additions must be on the named delete list.
    for table in (
        "context_edges", "context_nodes", "context_messages",
        "experiment_assignments", "mailing_list_subscribers",
    ):
        assert table in deleted, f"{table} missing from account-purge delete list"
    # FK-safe order: edges before nodes before messages.
    order = fake.rec["deleted"]
    assert order.index("context_edges") < order.index("context_nodes")
    assert order.index("context_nodes") < order.index("context_messages")


# ===========================================================================
# 2. Per-note purge — _purge_linked_context removes linked context rows
# ===========================================================================

class _NoteCtxChain:
    """Chain over an in-memory dict-of-tables; supports select/delete + eq filters."""

    def __init__(self, table, db, log):
        self._t = table
        self._db = db
        self._log = log
        self._op = None
        self._filters = []

    def select(self, *a, **k):
        self._op = "select"
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col, val):
        self._filters.append((col, str(val)))
        return self

    def _match(self, row):
        return all(str(row.get(c)) == v for c, v in self._filters)

    def execute(self):
        rows = self._db.setdefault(self._t, [])
        if self._op == "delete":
            kept = [r for r in rows if not self._match(r)]
            removed = [r for r in rows if self._match(r)]
            self._db[self._t] = kept
            self._log.append((self._t, "delete", len(removed)))
            return MagicMock(data=removed)
        matched = [dict(r) for r in rows if self._match(r)]
        return MagicMock(data=matched)


class _NoteCtxSupabase:
    def __init__(self, db):
        self._db = db
        self.log = []

    def table(self, name):
        return _NoteCtxChain(name, self._db, self.log)


@pytest.mark.asyncio
async def test_per_note_purge_removes_linked_context():
    from api.routers import delete as delete_router

    uid = uuid4()
    note_id = uuid4()
    other_note = uuid4()

    db = {
        "context_nodes": [
            {"id": "cn1", "user_id": str(uid), "knowledge_node_id": str(note_id)},
            {"id": "cn2", "user_id": str(uid), "knowledge_node_id": str(other_note)},
        ],
        "context_messages": [
            {"id": "cm1", "user_id": str(uid), "knowledge_node_id": str(note_id)},
            {"id": "cm2", "user_id": str(uid), "knowledge_node_id": str(other_note)},
        ],
        "context_edges": [
            {"id": "ce1", "user_id": str(uid), "from_node": "cn1", "to_node": "cn2"},
        ],
    }
    fake = _NoteCtxSupabase(db)

    with patch.object(delete_router, "get_supabase_client", return_value=fake):
        await delete_router._purge_linked_context(note_id, uid)

    # The note's linked context node + message are gone; the other note's remain.
    assert [r["id"] for r in db["context_nodes"]] == ["cn2"]
    assert [r["id"] for r in db["context_messages"]] == ["cm2"]
    # The edge referencing the purged node was removed (FK-safe: edges first).
    assert db["context_edges"] == []
    # Edge deletes happened before the node delete (order in the call log).
    kinds = [(t, op) for (t, op, _n) in fake.log]
    edge_del_idx = kinds.index(("context_edges", "delete"))
    node_del_idx = kinds.index(("context_nodes", "delete"))
    assert edge_del_idx < node_del_idx


@pytest.mark.asyncio
async def test_per_note_purge_soft_fails_on_error():
    """A context-cleanup error must NOT propagate (note delete must still proceed)."""
    from api.routers import delete as delete_router

    boom = MagicMock()
    boom.table.side_effect = RuntimeError("db down")
    with patch.object(delete_router, "get_supabase_client", return_value=boom):
        # Must not raise.
        await delete_router._purge_linked_context(uuid4(), uuid4())

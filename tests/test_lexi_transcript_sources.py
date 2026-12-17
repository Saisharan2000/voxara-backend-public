"""
Lexi "where this came from" → source TRANSCRIPTS (not extracted nodes), with the
reflect-reply rollup: a reply node (tap "Answer" on a follow-up, no source
transcript) references the RECORDING it followed up on via
reply --expands_on--> original --> original.source_transcript_id, deduped with it.

Self-contained: a chainable db stub + patched run_sync, so it doesn't depend on
the wider (separately flaky) knowledge/search test infra.
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import patch

from api.routers import lexi


class _Q:
    """Chainable PostgREST-ish stub returning preset .data on execute()."""

    def __init__(self, data):
        self._data = data

    def select(self, *a, **k):
        return self

    def eq(self, *a, **k):
        return self

    def in_(self, *a, **k):
        return self

    def order(self, *a, **k):
        return self

    def limit(self, *a, **k):
        return self

    def execute(self):
        return SimpleNamespace(data=self._data)


class _DB:
    def __init__(self, tables):
        self._tables = tables

    def table(self, name):
        return _Q(self._tables.get(name, []))


def _src(node_id, tx=None):
    return SimpleNamespace(
        id=node_id,
        source_transcript_id=tx,
        title="[encrypted]",
        content="a reply the user spoke",
        created_at="2026-07-06T00:00:00+00:00",
    )


async def _fake_run_sync(fn):
    return fn()


def _run(sources, db):
    with patch("api.routers.lexi.run_sync", _fake_run_sync):
        return asyncio.run(lexi._build_transcript_sources(sources, db, "u1", None))


def test_reply_rolls_into_parent_recording_and_dedupes():
    # A reply node (no tx) that expands_on an original whose recording is TX1, plus a
    # normal extracted node also from TX1 → collapse to ONE recording reference.
    sources = [_src("reply1", tx=None), _src("node2", tx="TX1")]
    db = _DB({
        "knowledge_connections": [{"from_node_id": "reply1", "to_node_id": "orig1"}],
        "knowledge_nodes": [{"id": "orig1", "source_transcript_id": "TX1"}],
        "transcripts": [{
            "id": "TX1", "edited_text": "had a blast at the wedding",
            "created_at": "2026-07-05T00:00:00+00:00", "is_encrypted": False,
        }],
    })
    out = _run(sources, db)
    assert len(out) == 1
    assert out[0]["id"] == "TX1"
    assert out[0]["source_type"] == "transcript"
    assert "wedding" in out[0]["title"]


def test_reply_without_resolvable_original_falls_back_to_node():
    # No expands_on edge (or original deleted) → the reply keeps a node reference so
    # the source is still shown, never dropped.
    sources = [_src("reply1", tx=None)]
    db = _DB({"knowledge_connections": [], "knowledge_nodes": [], "transcripts": []})
    out = _run(sources, db)
    assert len(out) == 1
    assert out[0]["id"] == "reply1"
    assert out[0]["source_type"] == "knowledge_node"


def test_plain_extracted_nodes_reference_their_recordings():
    sources = [_src("n1", tx="TXA"), _src("n2", tx="TXA"), _src("n3", tx="TXB")]
    db = _DB({
        "knowledge_connections": [],
        "knowledge_nodes": [],
        "transcripts": [
            {"id": "TXA", "edited_text": "note A", "created_at": "2026-07-05T00:00:00+00:00", "is_encrypted": False},
            {"id": "TXB", "edited_text": "note B", "created_at": "2026-07-04T00:00:00+00:00", "is_encrypted": False},
        ],
    })
    out = _run(sources, db)
    # TXA (from n1+n2, deduped) then TXB
    assert [r["id"] for r in out] == ["TXA", "TXB"]
    assert all(r["source_type"] == "transcript" for r in out)

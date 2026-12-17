"""
Recency re-ranking in SearchEngine.hybrid_search (diary retrieval).

Regression coverage for the "asked about my recent TODOs, got old notes" bug:
retrieval had no recency signal, so an old topically-similar note ranked equal to
a fresh one. hybrid_search now re-ranks by relevance * recency_weight, while the
per-result `score`/`rrf_score` (which the knowledge agent's relevance floor reads)
stay PURE RRF so an old-but-relevant note is never filtered out.

Self-contained: builds the engine via __new__ (no embedding model load) and stubs
the two leg searches, so it doesn't depend on the (separately broken) search infra.
"""

import asyncio
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock

from api.services.search_engine import SearchEngine

_NOW = datetime(2026, 7, 6, tzinfo=timezone.utc)


def _node(node_id, cosine, age_days):
    return {
        "id": node_id,
        "source_type": "knowledge_node",
        "title": None,
        "content": "x",
        "node_type": "note",
        "score": cosine,
        "created_at": (_NOW - timedelta(days=age_days)).isoformat(),
        "is_encrypted": False,
    }


def _engine(semantic_results, keyword_results=None):
    eng = SearchEngine.__new__(SearchEngine)  # skip __init__ (no embedding model)
    eng.keyword_search = AsyncMock(return_value=keyword_results or [])
    eng.semantic_search = AsyncMock(return_value=semantic_results)
    return eng


class TestRecencyWeight:
    def test_curve_is_monotonic_from_one_to_floor(self):
        w = lambda d: SearchEngine._recency_weight((_NOW - timedelta(days=d)).isoformat(), _NOW)
        assert w(0) == 1.0
        assert w(0) > w(14) > w(30) > w(90) > w(400)
        assert abs(w(30) - 0.7) < 1e-6  # 0.4 + 0.6*0.5
        assert w(100000) >= SearchEngine.RECENCY_FLOOR  # never below the floor

    def test_missing_or_bad_created_at_is_neutral(self):
        assert SearchEngine._recency_weight(None, _NOW) == 1.0
        assert SearchEngine._recency_weight("not-a-date", _NOW) == 1.0
        assert SearchEngine._recency_weight(123, _NOW) == 1.0


class TestHybridRecencyReRank:
    def test_recent_relevant_outranks_slightly_more_relevant_old(self):
        # Old note has HIGHER cosine (semantic returns it first) but is 120 days old;
        # the fresh note should still win after recency re-ranking.
        old = _node("old", cosine=0.42, age_days=120)
        recent = _node("recent", cosine=0.38, age_days=1)
        eng = _engine([old, recent])  # semantic order: old first (higher cosine)
        out = asyncio.run(eng.hybrid_search("q", "user-1", limit=10))
        assert out[0]["id"] == "recent"

    def test_much_more_relevant_old_note_still_surfaces_in_list(self):
        # Recency changes ORDER, not membership: an old relevant note is never dropped.
        old = _node("old", cosine=0.6, age_days=200)
        recent = _node("recent", cosine=0.31, age_days=1)
        eng = _engine([old, recent])
        out = asyncio.run(eng.hybrid_search("q", "user-1", limit=10))
        assert {r["id"] for r in out} == {"old", "recent"}  # both present

    def test_relevance_score_stays_pure_rrf_for_the_floor(self):
        # score/rrf_score must NOT include recency, so the agent's relevance floor
        # (which reads `score`) is unaffected by how old a note is.
        recent = _node("recent", cosine=0.5, age_days=1)
        eng = _engine([recent])
        out = asyncio.run(eng.hybrid_search("q", "user-1", limit=10))
        assert abs(out[0]["score"] - (1.0 / 61)) < 1e-9  # single semantic rank-1 → pure RRF
        assert out[0]["score"] == out[0]["rrf_score"]

"""
Phase 21.0 — Lexi Chat Endpoint Tests.

Tests for POST /lexi/chat.

All tests run fully offline — no real DB, LLM, or Supabase calls.
Mock pattern mirrors tests/api/test_storage_limits.py.
"""

import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

from api.entitlements.models import PlanId

# ---------------------------------------------------------------------------
# Path setup + heavy ML dependency mocks (before any local imports)
# ---------------------------------------------------------------------------
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

for _mod in [
    "sentence_transformers",
    "sentence_transformers.models",
    "sentence_transformers.util",
    "huggingface_hub",
    "huggingface_hub.utils",
    "transformers",
    "boto3",
    "botocore",
    "botocore.exceptions",
]:
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_client():
    """Create a FastAPI TestClient with auth dependency overridden."""
    from fastapi.testclient import TestClient
    from api.app import create_app
    from api.dependencies import get_current_user_id

    app = create_app()
    uid = uuid4()

    async def _override() -> UUID:
        return uid

    app.dependency_overrides[get_current_user_id] = _override
    return TestClient(app, raise_server_exceptions=False), uid


def _make_agent_mock(answer: str = "You recorded three sessions this week.") -> MagicMock:
    """Return a mock knowledge agent whose answer_query returns *answer*."""
    agent = MagicMock()
    response = MagicMock()
    response.answer = answer
    agent.answer_query = AsyncMock(return_value=response)
    return agent


_BASE_PAYLOAD = {"message": "Summarise my notes from last week"}


def _make_supabase_admin_mock(uid=None):
    """Return a mock supabase admin client that returns proper UUID for user lookup."""
    internal_uid = str(uid or uuid4())
    admin = MagicMock()

    # users table: .table("users").select("id").eq(...).maybe_single().execute()
    user_result = MagicMock()
    user_result.data = {"id": internal_uid}

    # knowledge_nodes table: .table("knowledge_nodes").select("id", count="exact").eq(...).limit(1).execute()
    node_result = MagicMock()
    node_result.count = 5  # has knowledge nodes → use normal path

    def _table(name):
        chain = MagicMock()
        if name == "users":
            chain.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = user_result
        elif name == "knowledge_nodes":
            chain.select.return_value.eq.return_value.limit.return_value.execute.return_value = node_result
        return chain

    # rpc(...): consume_lexi_quota → new count (allowed); refund_lexi_usage → count
    rpc_exec = MagicMock()
    rpc_exec.data = 1  # one slot consumed, under any monthly cap → allowed
    admin.rpc = MagicMock(return_value=MagicMock(execute=MagicMock(return_value=rpc_exec)))

    admin.table = _table
    return admin

# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestLexiChat:
    """Tests for POST /lexi/chat."""

    def test_success_returns_speech_display_credits(self):
        """Happy path: 200 with speech_text, display_text, credits_used=0 (CP2 quota-only)."""
        client, _ = _make_client()
        agent = _make_agent_mock()

        with (
            patch("api.routers.lexi._get_plan_id", return_value=PlanId.PROFESSIONAL),
            patch("api.routers.lexi.get_supabase_admin", return_value=_make_supabase_admin_mock()),
            patch("core.database.connection.get_supabase_client", return_value=MagicMock()),
            patch("api.services.search_engine.get_search_engine", return_value=MagicMock()),
            patch("api.services.knowledge_agent.get_knowledge_agent", return_value=agent),
        ):
            resp = client.post(
                "/lexi/chat",
                json=_BASE_PAYLOAD,
                headers={"Authorization": "Bearer fake-token"},
            )

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert "speech_text" in body
        assert "display_text" in body
        # CP2: Lexi no longer charges credits — gated solely by the monthly quota.
        assert body["credits_used"] == 0

    def test_speech_text_max_120_words(self):
        """speech_text must be <= 120 words even when LLM returns a long answer."""
        long_answer = " ".join([f"word{i}" for i in range(200)])
        client, _ = _make_client()
        agent = _make_agent_mock(answer=long_answer)

        with (
            patch("api.routers.lexi._get_plan_id", return_value=PlanId.POWER),
            patch("api.routers.lexi.get_supabase_admin", return_value=_make_supabase_admin_mock()),
            patch("core.database.connection.get_supabase_client", return_value=MagicMock()),
            patch("api.services.search_engine.get_search_engine", return_value=MagicMock()),
            patch("api.services.knowledge_agent.get_knowledge_agent", return_value=agent),
        ):
            resp = client.post("/lexi/chat", json=_BASE_PAYLOAD)

        assert resp.status_code == 200, resp.text
        body = resp.json()
        # Truncation: words <= 120, possibly ending with "..."
        word_count = len(body["speech_text"].replace("...", "").split())
        assert word_count <= 120, f"speech_text too long: {word_count} words"
        assert body["display_text"] == long_answer  # display_text is the full answer

    def test_quota_exceeded_returns_429(self):
        """CP2: 429 returned when the monthly Lexi quota is exhausted (no more credit gate)."""
        client, _ = _make_client()

        with (
            patch("api.routers.lexi._get_plan_id", return_value=PlanId.STUDENT),
            patch("api.routers.lexi.get_supabase_admin", return_value=_make_supabase_admin_mock()),
            # Atomic consume reports over-cap → endpoint must 429.
            patch("api.routers.lexi._consume_lexi_quota", return_value=(False, 50, 50)),
        ):
            resp = client.post("/lexi/chat", json=_BASE_PAYLOAD)

        assert resp.status_code == 429, resp.text
        detail = resp.json()["detail"]
        assert detail["error"] == "lexi_quota_exceeded"
        assert detail["limit"] == 50
        assert detail["used"] == 50

    def test_free_plan_allowed_returns_200(self):
        """CP2 free-for-all: FREE users now get a normal Lexi answer (quota-gated, not 403)."""
        client, _ = _make_client()
        agent = _make_agent_mock()

        with (
            patch("api.routers.lexi._get_plan_id", return_value=PlanId.FREE),
            patch("api.routers.lexi.get_supabase_admin", return_value=_make_supabase_admin_mock()),
            patch("core.database.connection.get_supabase_client", return_value=MagicMock()),
            patch("api.services.search_engine.get_search_engine", return_value=MagicMock()),
            patch("api.services.knowledge_agent.get_knowledge_agent", return_value=agent),
        ):
            resp = client.post("/lexi/chat", json=_BASE_PAYLOAD)

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert "speech_text" in body
        assert body["credits_used"] == 0

    def test_paid_plan_allowed(self):
        """Paid plans get 200 (Track 43: model routing resolves correctly)."""
        client, _ = _make_client()
        agent = _make_agent_mock()

        with (
            patch("api.routers.lexi._get_plan_id", return_value=PlanId.STUDENT),
            patch("api.routers.lexi.get_supabase_admin", return_value=_make_supabase_admin_mock()),
            patch("core.database.connection.get_supabase_client", return_value=MagicMock()),
            patch("api.services.search_engine.get_search_engine", return_value=MagicMock()),
            patch("api.services.knowledge_agent.get_knowledge_agent", return_value=agent),
        ):
            resp = client.post("/lexi/chat", json=_BASE_PAYLOAD)

        assert resp.status_code == 200, resp.text

    def test_conversation_history_capped_at_6_turns(self):
        """Only the last 6 turns from conversation_history are forwarded to the LLM."""
        client, _ = _make_client()
        agent = _make_agent_mock()

        # 10 turns labelled Turn 0 .. Turn 9; only turns 4-9 should appear
        history = [
            {"role": "user" if i % 2 == 0 else "assistant", "message": f"Turn {i}"}
            for i in range(10)
        ]

        with (
            patch("api.routers.lexi._get_plan_id", return_value=PlanId.PROFESSIONAL),
            patch("api.routers.lexi.get_supabase_admin", return_value=_make_supabase_admin_mock()),
            patch("core.database.connection.get_supabase_client", return_value=MagicMock()),
            patch("api.services.search_engine.get_search_engine", return_value=MagicMock()),
            patch("api.services.knowledge_agent.get_knowledge_agent", return_value=agent),
        ):
            resp = client.post(
                "/lexi/chat",
                json={"message": "New question", "conversation_history": history},
            )

        assert resp.status_code == 200, resp.text

        # Check what enriched_question was passed to answer_query
        call_kwargs = agent.answer_query.call_args
        question_passed = call_kwargs[1]["question"] if call_kwargs[1] else call_kwargs[0][0]

        assert "Turn 4" in question_passed, f"Expected Turn 4 in question: {question_passed}"
        assert "Turn 3" not in question_passed, f"Turn 3 (dropped) must not appear: {question_passed}"

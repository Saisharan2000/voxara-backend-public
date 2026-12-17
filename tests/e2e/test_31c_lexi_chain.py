"""
Track 31 Phase 31.C — Chat / Lexi / Report / Feedback E2E Chain Test.

Chain: lexi_chat → lexi_report → feedback_submit

Tests the AI assistant flow including credit deduction, content reporting,
and in-app feedback submission.
"""

import pytest
from uuid import uuid4
from datetime import datetime, timezone
from unittest.mock import patch, MagicMock, AsyncMock

from api.entitlements.models import PlanId
from tests.e2e.conftest import TEST_USER_UUID


# ============================================================================
# CHAIN TEST — Lexi → Report → Feedback
# ============================================================================


class TestLexiChain:
    """
    Sequential chain: Lexi chat → report flagged response → submit feedback.
    """

    def test_full_lexi_chain(self, authed_client, table_router):
        """
        Complete Lexi flow: chat → report → feedback.
        """
        # ---- Lexi pre-mocks ----
        # credit check: user has enough credits
        # plan check: user is on "student_pro" (no daily cap)
        # daily usage count: irrelevant for paid plans

        table_router.register("user_feedback", "select", [], count=0)
        table_router.register("users", "select", [{"id": str(TEST_USER_UUID), "subscription_state": "student_pro"}])
        table_router.register("knowledge_nodes", "select", [{"id": "fake-node"}], count=5)

        # Mock the LLM knowledge agent
        mock_answer = MagicMock()
        mock_answer.answer = "Based on your notes, quarterly revenue increased by 15% driven by enterprise contracts."

        with patch("api.routers.lexi._get_plan_id", return_value=PlanId.STUDENT), \
             patch("api.services.knowledge_agent.get_knowledge_agent") as mock_agent_factory, \
             patch("api.services.search_engine.get_search_engine") as mock_se, \
             patch("core.database.connection.get_supabase_client") as mock_sb:

            mock_agent = MagicMock()
            mock_agent.answer_query = AsyncMock(return_value=mock_answer)
            mock_agent_factory.return_value = mock_agent

            # ---- Step 1: Lexi chat ----
            resp = authed_client.post("/lexi/chat", json={
                "message": "What was our quarterly revenue?",
                "conversation_history": [],
            })
            assert resp.status_code == 200, f"Lexi chat failed: {resp.text}"
            lexi_data = resp.json()
            assert "speech_text" in lexi_data
            assert "display_text" in lexi_data
            # CP2: Lexi is quota-gated, no longer charges credits.
            assert lexi_data["credits_used"] == 0
            assert "revenue" in lexi_data["display_text"].lower()

        # ---- Step 2: Report flagged Lexi response ----
        table_router.register("lexi_reports", "insert", [{"id": str(uuid4())}])

        with patch("auth.client.get_supabase_admin") as mock_admin:
            mock_admin.return_value = MagicMock()
            mock_admin.return_value.table.return_value.insert.return_value.execute.return_value = MagicMock(data=[{"id": str(uuid4())}])

            resp = authed_client.post("/lexi/report", json={
                "session_id": "test-session-123",
                "message_index": 0,
                "reason": "Response contained inaccurate revenue figure",
            })
        assert resp.status_code == 200, f"Lexi report failed: {resp.text}"
        assert resp.json()["status"] == "received"

        # ---- Step 3: Submit feedback ----
        feedback_id = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        table_router.register("user_feedback", "insert", [{
            "id": feedback_id,
            "user_id": str(TEST_USER_UUID),
            "feedback_type": "bug",
            "message": "Lexi gave wrong revenue numbers",
            "context": "lexi",
            "app_version": "1.0.0",
            "plan_tier": "student_pro",
            "processed": False,
            "created_at": now,
        }])
        # Rate limit check: 0 submissions today
        table_router.register("user_feedback", "select", [], count=0)

        resp = authed_client.post("/feedback", json={
            "feedback_type": "bug",
            "message": "Lexi gave wrong revenue numbers",
            "context": "lexi",
            "app_version": "1.0.0",
        })
        assert resp.status_code == 201, f"Feedback submit failed: {resp.text}"
        fb_data = resp.json()
        assert "id" in fb_data
        assert fb_data["message"] == "Feedback received. Thank you!"


# ============================================================================
# INDIVIDUAL STEP TESTS
# ============================================================================


class TestLexiChat:
    """Lexi chat endpoint tests."""

    def test_lexi_chat_success(self, authed_client, table_router):
        """Basic Lexi chat returns speech_text + display_text."""
        mock_answer = MagicMock()
        mock_answer.answer = "Here is a short answer about your notes."

        with patch("api.routers.lexi._get_plan_id", return_value=PlanId.STUDENT), \
             patch("api.services.knowledge_agent.get_knowledge_agent") as mock_af, \
             patch("api.services.search_engine.get_search_engine"), \
             patch("core.database.connection.get_supabase_client"):

            mock_agent = MagicMock()
            mock_agent.answer_query = AsyncMock(return_value=mock_answer)
            mock_af.return_value = mock_agent

            resp = authed_client.post("/lexi/chat", json={
                "message": "Tell me about my notes",
            })
        assert resp.status_code == 200
        data = resp.json()
        # CP2: quota-gated, no credit charge.
        assert data["credits_used"] == 0
        assert len(data["speech_text"]) > 0

    def test_lexi_chat_quota_exceeded(self, authed_client, table_router):
        """CP2: 429 when the monthly Lexi quota is exhausted (replaces the old credit-402 gate)."""
        with patch("api.routers.lexi._get_plan_id", return_value=PlanId.STUDENT), \
             patch("api.routers.lexi._consume_lexi_quota", return_value=(False, 50, 50)):

            resp = authed_client.post("/lexi/chat", json={
                "message": "Hello Lexi",
            })
        assert resp.status_code == 429
        assert resp.json()["detail"]["error"] == "lexi_quota_exceeded"

    def test_lexi_chat_free_plan_allowed(self, authed_client, table_router):
        """CP2 free-for-all: FREE users now get a normal Lexi answer (quota-gated, not 403)."""
        from api.entitlements.models import PlanId
        mock_answer = MagicMock()
        mock_answer.answer = "Here is what your notes say."

        with patch("api.routers.lexi._get_plan_id", return_value=PlanId.FREE), \
             patch("api.services.knowledge_agent.get_knowledge_agent") as mock_af, \
             patch("api.services.search_engine.get_search_engine"), \
             patch("core.database.connection.get_supabase_client"):

            mock_agent = MagicMock()
            mock_agent.answer_query = AsyncMock(return_value=mock_answer)
            mock_af.return_value = mock_agent

            resp = authed_client.post("/lexi/chat", json={
                "message": "Hello Lexi",
            })
        assert resp.status_code == 200
        assert resp.json()["credits_used"] == 0

    def test_lexi_chat_with_conversation_history(self, authed_client, table_router):
        """Conversation history is forwarded to the LLM."""
        mock_answer = MagicMock()
        mock_answer.answer = "Following up on that topic..."

        with patch("api.routers.lexi._get_plan_id", return_value=PlanId.STUDENT), \
             patch("api.services.knowledge_agent.get_knowledge_agent") as mock_af, \
             patch("api.services.search_engine.get_search_engine"), \
             patch("core.database.connection.get_supabase_client"):

            mock_agent = MagicMock()
            mock_agent.answer_query = AsyncMock(return_value=mock_answer)
            mock_af.return_value = mock_agent

            resp = authed_client.post("/lexi/chat", json={
                "message": "Tell me more",
                "conversation_history": [
                    {"role": "user", "message": "What are my notes about?"},
                    {"role": "assistant", "message": "Your notes cover AI and revenue."},
                ],
            })
        assert resp.status_code == 200
        # Verify the enriched question included conversation history
        call_args = mock_agent.answer_query.call_args
        assert "Conversation so far" in call_args.kwargs.get("question", call_args[1].get("question", ""))


class TestLexiReport:
    """Lexi content report endpoint tests."""

    def test_report_success(self, authed_client, table_router):
        with patch("auth.client.get_supabase_admin") as mock_admin:
            mock_admin.return_value = MagicMock()
            mock_admin.return_value.table.return_value.insert.return_value.execute.return_value = MagicMock(data=[{}])

            resp = authed_client.post("/lexi/report", json={
                "session_id": "sess-abc",
                "message_index": 2,
                "reason": "Hallucinated facts",
            })
        assert resp.status_code == 200
        assert resp.json()["status"] == "received"

    def test_report_without_reason(self, authed_client, table_router):
        """Reason is optional."""
        with patch("auth.client.get_supabase_admin") as mock_admin:
            mock_admin.return_value = MagicMock()
            mock_admin.return_value.table.return_value.insert.return_value.execute.return_value = MagicMock(data=[{}])

            resp = authed_client.post("/lexi/report", json={
                "session_id": "sess-abc",
                "message_index": 0,
            })
        assert resp.status_code == 200


class TestFeedback:
    """Feedback submission endpoint tests."""

    def test_submit_feedback_success(self, authed_client, table_router):
        fid = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        table_router.register("user_feedback", "insert", [{
            "id": fid, "user_id": str(TEST_USER_UUID),
            "feedback_type": "feature", "message": "Add dark mode",
            "context": "settings", "app_version": "1.0.0",
            "plan_tier": None, "processed": False, "created_at": now,
        }])
        table_router.register("user_feedback", "select", [], count=0)
        table_router.register("users", "select", [{"id": str(TEST_USER_UUID), "subscription_state": None}])

        resp = authed_client.post("/feedback", json={
            "feedback_type": "feature",
            "message": "Add dark mode",
            "context": "settings",
        })
        assert resp.status_code == 201

    def test_submit_feedback_rate_limited(self, authed_client, table_router):
        """429 when daily feedback limit exceeded."""
        table_router.register("user_feedback", "select", [], count=5)

        resp = authed_client.post("/feedback", json={
            "feedback_type": "bug",
            "message": "Something is broken",
        })
        assert resp.status_code == 429

    def test_submit_feedback_empty_message_rejected(self, authed_client, table_router):
        """Empty message is rejected by Pydantic validation."""
        resp = authed_client.post("/feedback", json={
            "feedback_type": "bug",
            "message": "",
        })
        assert resp.status_code == 422

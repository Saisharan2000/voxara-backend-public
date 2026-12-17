"""
Track 31 Phase 31.D — Entitlement Enforcement E2E Chain Test.

Chain: free plan blocked → verify 403 → "upgrade" → verify access granted

Tests the feature gate enforcement across different plan states and
subscription transitions, ensuring that:
- Free users are blocked from premium features
- Paid users get full access
- Degraded/throttled states are handled correctly
"""

import pytest
from uuid import UUID, uuid4
from unittest.mock import patch, MagicMock, AsyncMock

from tests.e2e.conftest import (
    TEST_USER_UUID,
    _make_allow_decision,
    _make_deny_decision,
    make_transcript,
    make_knowledge_node,
    encrypted_transcript_payload,
)


# ============================================================================
# CHAIN TEST — Entitlement Lifecycle
# ============================================================================


class TestEntitlementChain:
    """
    Free-for-all node policy: notes are unlimited; the node cap is a high safety
    ceiling (was a tiered paywall at 25 with an upgrade prompt).
    """

    def test_entitlement_lifecycle(self, authed_client, table_router):
        """
        Free-for-all node policy (was tiered "free blocked at 25 → upgrade to pro"):
        1. Free user creates transcript (allowed — notes are unlimited)
        2. Free user PAST the old 25 cap still creates nodes (201) — the fix
        3. The 10k safety ceiling still guards runaway/abuse (403)
        """
        # ---- Step 1: Free user creates transcript (allowed) ----
        tid = str(uuid4())
        row = make_transcript(transcript_id=tid, raw_text="Free user note")
        table_router.register("transcripts", "insert", [row])
        table_router.register("users", "select", [{"id": str(TEST_USER_UUID), "audio_storage_bytes": 0, "plan_id": "free"}])
        table_router.register("subscriptions", "select", [{"plan_name": "free"}])

        resp = authed_client.post("/transcripts", json=encrypted_transcript_payload("Free user note"))
        assert resp.status_code == 201, f"Free user transcript create should succeed: {resp.text}"

        # ---- Step 2: Free user PAST the old 25 cap still creates nodes (free-for-all) ----
        # 25 nodes used to 403 with an upgrade prompt; the cap is now a high ceiling.
        table_router.register("knowledge_nodes", "select", [], count=25)
        table_router.register("users", "select", [{"id": str(TEST_USER_UUID), "plan_id": "free"}])
        table_router.register("subscriptions", "select", [{"plan_name": "free"}])
        table_router.register("knowledge_nodes", "insert", [make_knowledge_node(node_id=str(uuid4()), title="26th Node")])

        with patch("api.services.embedding_service.get_embedding_service") as mock_emb:
            mock_svc = MagicMock()
            mock_svc.generate_embedding.return_value = [0.5] * 384
            mock_emb.return_value = mock_svc

            resp = authed_client.post("/knowledge/nodes", json={
                "title": "26th Node",
                "content": "Free-for-all: not blocked anymore.",
                "node_type": "note",
            })
        assert resp.status_code == 201, f"Free user past the old 25 cap should now succeed: {resp.text}"

        # ---- Step 3: The high safety ceiling still guards runaway/abuse ----
        # At the 10k ceiling the mechanism still blocks (a guard, not a paywall).
        table_router.register("users", "select", [{"id": str(TEST_USER_UUID), "plan_id": "free"}])
        table_router.register("subscriptions", "select", [{"plan_name": "free"}])
        table_router.register("knowledge_nodes", "select", [], count=10000)

        with patch("api.services.embedding_service.get_embedding_service") as mock_emb:
            mock_svc = MagicMock()
            mock_svc.generate_embedding.return_value = [0.5] * 384
            mock_emb.return_value = mock_svc

            resp = authed_client.post("/knowledge/nodes", json={
                "title": "Node at ceiling",
                "content": "At the 10k safety ceiling this is blocked.",
                "node_type": "note",
            })
        assert resp.status_code == 403, f"At the 10k ceiling node creation is blocked: {resp.text}"
        assert resp.json()["detail"]["error"] == "node_limit_reached"


# ============================================================================
# INDIVIDUAL ENTITLEMENT TESTS
# ============================================================================


class TestNodeLimitEnforcement:
    """Knowledge node count limit by plan."""

    def test_free_plan_allows_under_limit(self, authed_client, table_router):
        """Free user with < 25 nodes can create more."""
        table_router.register("knowledge_nodes", "select", [], count=10)
        table_router.register("users", "select", [{"id": str(TEST_USER_UUID), "plan_id": "free"}])
        table_router.register("subscriptions", "select", [{"plan_name": "free"}])

        nid = str(uuid4())
        row = make_knowledge_node(node_id=nid)
        table_router.register("knowledge_nodes", "insert", [row])

        with patch("api.services.embedding_service.get_embedding_service") as mock_emb:
            mock_svc = MagicMock()
            mock_svc.generate_embedding.return_value = [0.5] * 384
            mock_emb.return_value = mock_svc

            resp = authed_client.post("/knowledge/nodes", json={
                "title": "Within Limit",
                "content": "Should succeed",
                "node_type": "note",
            })
        assert resp.status_code == 201

    def test_free_plan_allows_past_old_cap(self, authed_client, table_router):
        """Free-for-all: a free user PAST the old 25-node cap can still create nodes
        (was a 403 upgrade-prompt paywall; the cap is now a high safety ceiling)."""
        table_router.register("knowledge_nodes", "select", [], count=25)
        table_router.register("users", "select", [{"id": str(TEST_USER_UUID), "plan_id": "free"}])
        table_router.register("subscriptions", "select", [{"plan_name": "free"}])
        table_router.register("knowledge_nodes", "insert", [make_knowledge_node(node_id=str(uuid4()))])

        with patch("api.services.embedding_service.get_embedding_service") as mock_emb:
            mock_svc = MagicMock()
            mock_svc.generate_embedding.return_value = [0.5] * 384
            mock_emb.return_value = mock_svc

            resp = authed_client.post("/knowledge/nodes", json={
                "title": "Past Old Cap",
                "content": "Free-for-all: not blocked at 25 anymore",
                "node_type": "note",
            })
        assert resp.status_code == 201

    def test_student_plan_allows_100_nodes(self, authed_client, table_router):
        """Student plan with 80 nodes can create more (limit 100)."""
        table_router.register("knowledge_nodes", "select", [], count=80)
        table_router.register("users", "select", [{"id": str(TEST_USER_UUID), "plan_id": "student_pro"}])
        table_router.register("subscriptions", "select", [{"plan_name": "student_pro"}])

        nid = str(uuid4())
        row = make_knowledge_node(node_id=nid)
        table_router.register("knowledge_nodes", "insert", [row])

        with patch("api.services.embedding_service.get_embedding_service") as mock_emb:
            mock_svc = MagicMock()
            mock_svc.generate_embedding.return_value = [0.5] * 384
            mock_emb.return_value = mock_svc

            resp = authed_client.post("/knowledge/nodes", json={
                "title": "Student Node",
                "content": "Should succeed under student limit",
                "node_type": "note",
            })
        assert resp.status_code == 201

    def test_power_plan_unlimited_nodes(self, authed_client, table_router):
        """Power plan has unlimited nodes (max_nodes=None)."""
        table_router.register("knowledge_nodes", "select", [], count=5000)
        table_router.register("users", "select", [{"id": str(TEST_USER_UUID), "plan_id": "power"}])
        table_router.register("subscriptions", "select", [{"plan_name": "power"}])

        nid = str(uuid4())
        row = make_knowledge_node(node_id=nid)
        table_router.register("knowledge_nodes", "insert", [row])

        with patch("api.services.embedding_service.get_embedding_service") as mock_emb:
            mock_svc = MagicMock()
            mock_svc.generate_embedding.return_value = [0.5] * 384
            mock_emb.return_value = mock_svc

            resp = authed_client.post("/knowledge/nodes", json={
                "title": "Power Node",
                "content": "Should succeed — unlimited",
                "node_type": "note",
            })
        assert resp.status_code == 201


class TestStorageQuotaEnforcement:
    """Audio storage quota by plan."""

    def test_storage_quota_blocks_when_exceeded(self, authed_client, table_router):
        """Free plan (0.2 GB) blocks upload when storage is full."""
        # 0.2 GB = 214_748_364 bytes; current = 200_000_000
        table_router.register("users", "select", [{"id": str(TEST_USER_UUID), "audio_storage_bytes": 200_000_000, "plan_id": "free"}])
        table_router.register("subscriptions", "select", [{"plan_name": "free"}])

        resp = authed_client.post("/transcripts", json=encrypted_transcript_payload(
            "Large file upload", audio_duration_seconds=600, file_size_bytes=50_000_000,
        ))
        assert resp.status_code == 403
        detail = resp.json()["detail"]
        assert detail["error"] == "storage_limit_reached"
        assert detail["upgrade_prompt"] is True

    def test_storage_quota_allows_when_under_limit(self, authed_client, table_router):
        """Free plan allows upload when under quota."""
        table_router.register("users", "select", [{"id": str(TEST_USER_UUID), "audio_storage_bytes": 1_000_000, "plan_id": "free"}])
        table_router.register("subscriptions", "select", [{"plan_name": "free"}])

        tid = str(uuid4())
        row = make_transcript(transcript_id=tid)
        table_router.register("transcripts", "insert", [row])

        resp = authed_client.post("/transcripts", json=encrypted_transcript_payload(
            "Small upload", audio_duration_seconds=30, file_size_bytes=500_000,
        ))
        assert resp.status_code == 201


class TestLexiQuotaEnforcement:
    """CP2 Lexi quota-only enforcement (free-for-all access; monthly quota is the single meter)."""

    def test_lexi_429_quota_exceeded(self, authed_client, table_router):
        """Lexi returns 429 when the monthly quota is exhausted (replaces old credit-402)."""
        from api.entitlements.models import PlanId

        with patch("api.routers.lexi._get_plan_id", return_value=PlanId.STUDENT), \
             patch("api.routers.lexi._consume_lexi_quota", return_value=(False, 50, 50)):

            resp = authed_client.post("/lexi/chat", json={
                "message": "Hello",
            })
        assert resp.status_code == 429
        detail = resp.json()["detail"]
        assert detail["error"] == "lexi_quota_exceeded"
        assert detail["limit"] == 50
        assert detail["used"] == 50

    def test_lexi_free_plan_allowed(self, authed_client, table_router):
        """CP2 free-for-all: FREE plan now gets a normal 200 Lexi answer (quota-gated, not 403)."""
        from api.entitlements.models import PlanId
        mock_answer = MagicMock()
        mock_answer.answer = "Response from Lexi for a free user"

        with patch("api.routers.lexi._get_plan_id", return_value=PlanId.FREE), \
             patch("api.services.knowledge_agent.get_knowledge_agent") as mock_af, \
             patch("api.services.search_engine.get_search_engine"), \
             patch("core.database.connection.get_supabase_client"):

            mock_agent = MagicMock()
            mock_agent.answer_query = AsyncMock(return_value=mock_answer)
            mock_af.return_value = mock_agent

            resp = authed_client.post("/lexi/chat", json={
                "message": "Hello",
            })
        assert resp.status_code == 200
        assert resp.json()["credits_used"] == 0

    def test_lexi_paid_plan_allowed(self, authed_client, table_router):
        """Paid plan user gets 200 (model routing resolves; quota-gated)."""
        from api.entitlements.models import PlanId
        mock_answer = MagicMock()
        mock_answer.answer = "Response from Lexi"

        with patch("api.routers.lexi._get_plan_id", return_value=PlanId.PROFESSIONAL), \
             patch("api.services.knowledge_agent.get_knowledge_agent") as mock_af, \
             patch("api.services.search_engine.get_search_engine"), \
             patch("core.database.connection.get_supabase_client"):

            mock_agent = MagicMock()
            mock_agent.answer_query = AsyncMock(return_value=mock_answer)
            mock_af.return_value = mock_agent

            resp = authed_client.post("/lexi/chat", json={
                "message": "Hello",
            })
        assert resp.status_code == 200
        assert resp.json()["credits_used"] == 0


class TestFeedbackRateLimit:
    """Feedback daily rate limit enforcement."""

    def test_feedback_rate_limit_blocks_at_5(self, authed_client, table_router):
        """5 feedback submissions per day → 429 on 6th."""
        table_router.register("user_feedback", "select", [], count=5)

        resp = authed_client.post("/feedback", json={
            "feedback_type": "other",
            "message": "Too many feedbacks today",
        })
        assert resp.status_code == 429

    def test_feedback_allows_under_limit(self, authed_client, table_router):
        """Under daily limit → 201."""
        fid = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        table_router.register("user_feedback", "select", [], count=2)
        table_router.register("user_feedback", "insert", [{
            "id": fid, "user_id": str(TEST_USER_UUID),
            "feedback_type": "praise", "message": "Great app!",
            "context": None, "app_version": None,
            "plan_tier": None, "processed": False, "created_at": now,
        }])
        table_router.register("users", "select", [{"id": str(TEST_USER_UUID), "subscription_state": None}])

        resp = authed_client.post("/feedback", json={
            "feedback_type": "praise",
            "message": "Great app!",
        })
        assert resp.status_code == 201


# Need datetime import for test above
from datetime import datetime, timezone

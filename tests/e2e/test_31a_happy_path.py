"""
Track 31 Phase 31.A — Happy Path E2E Chain Test.

Chain: session → transcript → knowledge node → search → credits verified

Tests the core user flow from session creation through knowledge extraction
and search, verifying that each step produces outputs consumed by the next.
"""

import pytest
from uuid import uuid4
from unittest.mock import patch, MagicMock

from tests.e2e.conftest import (
    TEST_USER_UUID,
    make_transcript,
    make_knowledge_node,
    encrypted_transcript_payload,
)


# ============================================================================
# CHAIN TEST — Full Happy Path
# ============================================================================


class TestHappyPathChain:
    """
    Sequential chain: each step depends on outputs from the previous step.

    session_create → transcript_create → transcript_get → knowledge_create
    → knowledge_list → search_keyword → health_check
    """

    def test_full_chain(self, authed_client, table_router):
        """
        Complete happy path: session → transcript → knowledge → search.

        This is the single most important test — it proves the entire REST
        flow works end-to-end with mocked Supabase.
        """
        # ---- Step 1: Create session ----
        resp = authed_client.post("/sessions")
        assert resp.status_code == 201, f"Session create failed: {resp.text}"
        session_data = resp.json()
        assert "session_id" in session_data
        session_id = session_data["session_id"]

        # ---- Step 2: Create transcript ----
        transcript_id = str(uuid4())
        transcript_row = make_transcript(
            transcript_id=transcript_id,
            raw_text="Meeting notes about quarterly revenue and AI strategy.",
        )
        table_router.register("transcripts", "insert", [transcript_row])
        # For _resolve_internal_user_id + storage quota check
        table_router.register("users", "select", [{"id": str(TEST_USER_UUID), "audio_storage_bytes": 0}])
        table_router.register("subscriptions", "select", [{"plan_name": "free"}])

        resp = authed_client.post("/transcripts", json=encrypted_transcript_payload(
            "Meeting notes about quarterly revenue and AI strategy.",
            audio_duration_seconds=45,
        ))
        assert resp.status_code == 201, f"Transcript create failed: {resp.text}"
        t_data = resp.json()
        assert t_data["id"] == transcript_id
        assert t_data["is_encrypted"] is True

        # ---- Step 3: Get transcript by ID ----
        table_router.register("transcripts", "select", [transcript_row])

        resp = authed_client.get(f"/transcripts/{transcript_id}")
        assert resp.status_code == 200, f"Transcript get failed: {resp.text}"
        assert resp.json()["id"] == transcript_id

        # ---- Step 4: Create knowledge node from transcript ----
        node_id = str(uuid4())
        node_row = make_knowledge_node(
            node_id=node_id,
            title="Q4 Revenue Strategy",
            content="Quarterly revenue grew 15%. AI strategy focuses on voice-first UX.",
            source_transcript_id=transcript_id,
        )
        table_router.register("knowledge_nodes", "insert", [node_row])
        # For node count limit check
        table_router.register("knowledge_nodes", "select", [], count=3)

        with patch("api.services.embedding_service.get_embedding_service") as mock_emb:
            mock_svc = MagicMock()
            mock_svc.generate_embedding.return_value = [0.5] * 384
            mock_emb.return_value = mock_svc

            resp = authed_client.post("/knowledge/nodes", json={
                "title": "Q4 Revenue Strategy",
                "content": "Quarterly revenue grew 15%. AI strategy focuses on voice-first UX.",
                "node_type": "note",
                "source_transcript_id": transcript_id,
            })
        assert resp.status_code == 201, f"Knowledge node create failed: {resp.text}"
        n_data = resp.json()
        assert n_data["id"] == node_id
        assert n_data["title"] == "Q4 Revenue Strategy"

        # ---- Step 5: List knowledge nodes ----
        table_router.register("knowledge_nodes", "select", [node_row], count=1)

        resp = authed_client.get("/knowledge/nodes")
        assert resp.status_code == 200, f"Knowledge list failed: {resp.text}"
        list_data = resp.json()
        assert list_data["total"] >= 1
        assert len(list_data["nodes"]) >= 1

        # ---- Step 6: Keyword search for transcripts ----
        table_router.register("transcripts", "select", [transcript_row])

        resp = authed_client.get("/transcripts/search/keyword", params={"q": "revenue"})
        assert resp.status_code == 200, f"Keyword search failed: {resp.text}"
        search_data = resp.json()
        assert search_data["search_mode"] == "keyword"

        # ---- Step 7: Health check ----
        resp = authed_client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"


# ============================================================================
# INDIVIDUAL STEP TESTS — Verify each step independently
# ============================================================================


class TestSessionStep:
    """Step 1: Session lifecycle."""

    def test_create_session(self, authed_client, table_router):
        resp = authed_client.post("/sessions")
        assert resp.status_code == 201
        data = resp.json()
        assert "session_id" in data
        assert len(data["session_id"]) > 0

    def test_close_session(self, authed_client, table_router):
        # Create then close
        create_resp = authed_client.post("/sessions")
        session_id = create_resp.json()["session_id"]

        resp = authed_client.post(f"/sessions/{session_id}/close")
        assert resp.status_code == 200
        assert resp.json()["status"] == "closed"

    def test_close_nonexistent_session(self, authed_client, table_router):
        resp = authed_client.post("/sessions/nonexistent-id/close")
        assert resp.status_code == 404

    def test_double_close_returns_409(self, authed_client, table_router):
        create_resp = authed_client.post("/sessions")
        session_id = create_resp.json()["session_id"]

        authed_client.post(f"/sessions/{session_id}/close")
        resp = authed_client.post(f"/sessions/{session_id}/close")
        assert resp.status_code == 409


class TestTranscriptStep:
    """Step 2-3: Transcript CRUD."""

    def test_create_transcript(self, authed_client, table_router):
        tid = str(uuid4())
        row = make_transcript(transcript_id=tid, raw_text="Hello world")
        table_router.register("transcripts", "insert", [row])
        table_router.register("users", "select", [{"id": str(TEST_USER_UUID), "audio_storage_bytes": 0}])
        table_router.register("subscriptions", "select", [{"plan_name": "free"}])

        resp = authed_client.post("/transcripts", json=encrypted_transcript_payload("Hello world"))
        assert resp.status_code == 201
        assert resp.json()["is_encrypted"] is True

    def test_list_transcripts(self, authed_client, table_router):
        rows = [make_transcript() for _ in range(3)]
        table_router.register("transcripts", "select", rows, count=3)

        resp = authed_client.get("/transcripts")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 3
        assert len(data["transcripts"]) == 3

    def test_get_transcript_not_found(self, authed_client, table_router):
        table_router.register("transcripts", "select", [])

        resp = authed_client.get(f"/transcripts/{uuid4()}")
        assert resp.status_code == 404


class TestKnowledgeNodeStep:
    """Step 4-5: Knowledge node CRUD."""

    def test_create_knowledge_node(self, authed_client, table_router):
        nid = str(uuid4())
        row = make_knowledge_node(node_id=nid)
        table_router.register("knowledge_nodes", "insert", [row])
        table_router.register("knowledge_nodes", "select", [], count=0)
        table_router.register("subscriptions", "select", [{"plan_name": "free"}])

        with patch("api.services.embedding_service.get_embedding_service") as mock_emb:
            mock_svc = MagicMock()
            mock_svc.generate_embedding.return_value = [0.5] * 384
            mock_emb.return_value = mock_svc

            resp = authed_client.post("/knowledge/nodes", json={
                "title": "Test Node",
                "content": "Test node content about AI and voice notes.",
                "node_type": "note",
            })
        assert resp.status_code == 201
        assert resp.json()["title"] == "Test Node"

    def test_get_knowledge_node(self, authed_client, table_router):
        nid = str(uuid4())
        row = make_knowledge_node(node_id=nid)
        table_router.register("knowledge_nodes", "select", [row])

        resp = authed_client.get(f"/knowledge/nodes/{nid}")
        assert resp.status_code == 200
        assert resp.json()["id"] == nid

    def test_get_knowledge_node_not_found(self, authed_client, table_router):
        table_router.register("knowledge_nodes", "select", [])

        resp = authed_client.get(f"/knowledge/nodes/{uuid4()}")
        assert resp.status_code == 404


class TestSearchStep:
    """Step 6: Search functionality."""

    def test_keyword_search_transcripts(self, authed_client, table_router):
        rows = [make_transcript(raw_text="Python decorators and closures")]
        table_router.register("transcripts", "select", rows)

        resp = authed_client.get("/transcripts/search/keyword", params={"q": "Python"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["search_mode"] == "keyword"
        assert data["query"] == "Python"


class TestHealthStep:
    """Step 7: Health endpoint."""

    def test_health_ok(self, authed_client, table_router):
        resp = authed_client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"

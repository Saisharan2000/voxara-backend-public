"""
Integration tests for Track 8 Addendum — Storage Limits.

Tests:
  1. Node cap: 403 when user is at their plan's node limit
  2. Power plan: bypasses node cap (max_nodes = None)
  3. Audio storage: 403 when user is at their plan's storage quota
  4. Audio storage: counter incremented via RPC after successful upload

All tests run fully offline — no real DB or S3 calls.
"""

import base64
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

# ---------------------------------------------------------------------------
# Path setup (same pattern as other tests/api/ tests)
# ---------------------------------------------------------------------------
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_app_client():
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


def _encrypted_transcript_payload(text: str = "Hello", file_size_bytes: int = None) -> dict:
    """Build a valid encrypted transcript POST body for tests."""
    from core.encryption import encrypt_text
    key = os.urandom(32)
    ct, iv, tag = encrypt_text(text, key)
    payload = {
        "encrypted_text": base64.b64encode(ct).decode(),
        "encryption_iv": base64.b64encode(iv).decode(),
        "encryption_auth_tag": base64.b64encode(tag).decode(),
        "encryption_key": base64.b64encode(key).decode(),
    }
    if file_size_bytes is not None:
        payload["file_size_bytes"] = file_size_bytes
    return payload


def _supabase_count_mock(count: int) -> MagicMock:
    """Supabase mock whose .select(...).eq(...).eq(...).execute() returns count."""
    chain = MagicMock()
    chain.execute.return_value = MagicMock(count=count)
    chain.eq.return_value = chain
    chain.select.return_value = chain

    mock_sb = MagicMock()
    mock_sb.table.return_value = chain
    return mock_sb


_NODE_PAYLOAD = {"content": "Test node content", "node_type": "note"}

# FREE plan audio limit in bytes: int(0.2 * 1024**3)
_FREE_LIMIT_BYTES = int(0.2 * 1024 * 1024 * 1024)  # 214 748 364


class TestStorageLimits:
    """Track 8 Addendum — node cap and audio storage limit enforcement."""

    # -------------------------------------------------------------------
    # Test 1 — node cap 403
    # -------------------------------------------------------------------

    def test_node_limit_403_at_cap(self):
        """
        POST /knowledge/nodes → 403 with node_limit_reached when
        current node count equals the plan's max_nodes.
        """
        client, _ = _make_app_client()

        with (
            patch("api.routers.knowledge._get_max_nodes_for_user", return_value=25),
            patch(
                "api.routers.knowledge.get_supabase_client",
                return_value=_supabase_count_mock(25),  # at limit
            ),
        ):
            resp = client.post("/knowledge/nodes", json=_NODE_PAYLOAD)

        assert resp.status_code == 403, resp.json()
        detail = resp.json()["detail"]
        assert detail["error"] == "node_limit_reached"
        assert detail["upgrade_prompt"] is True

    # -------------------------------------------------------------------
    # Test 2 — Power plan bypasses node cap
    # -------------------------------------------------------------------

    def test_power_plan_bypasses_node_cap(self):
        """
        POST /knowledge/nodes → never 403 when max_nodes is None (Power plan).
        Even with a very high existing count the guard must be skipped.
        """
        client, _ = _make_app_client()

        with (
            patch("api.routers.knowledge._get_max_nodes_for_user", return_value=None),
            patch(
                "api.routers.knowledge.get_supabase_client",
                return_value=_supabase_count_mock(999_999),
            ),
        ):
            resp = client.post("/knowledge/nodes", json=_NODE_PAYLOAD)

        assert resp.status_code != 403, (
            f"Power plan should never trigger node 403, got {resp.status_code}: {resp.json()}"
        )

    # -------------------------------------------------------------------
    # Test 3 — audio storage 403
    # -------------------------------------------------------------------

    def test_audio_storage_limit_403(self):
        """
        POST /transcripts with file_size_bytes=1 → 403 with storage_limit_reached
        when user's current storage equals the plan limit (no room for 1 more byte).
        """
        client, _ = _make_app_client()

        # current == limit → current + 1 > limit → 403
        exhausted = (_FREE_LIMIT_BYTES, _FREE_LIMIT_BYTES)

        with patch(
            "api.routers.transcripts._get_audio_storage_info",
            return_value=exhausted,
        ):
            resp = client.post(
                "/transcripts",
                json=_encrypted_transcript_payload("Hello", file_size_bytes=1),
            )

        assert resp.status_code == 403, resp.json()
        detail = resp.json()["detail"]
        assert detail["error"] == "storage_limit_reached"
        assert detail["upgrade_prompt"] is True

    # -------------------------------------------------------------------
    # Test 4 — storage counter incremented on successful upload
    # -------------------------------------------------------------------

    def test_audio_storage_increments_on_upload(self):
        """
        POST /transcripts with file_size_bytes=5000 → on success,
        client.rpc("increment_audio_storage", {p_user_id, p_bytes: 5000}) is called.
        """
        client, uid = _make_app_client()

        # Plenty of space available — storage check must pass
        ample = (0, 10 ** 12)

        # Minimal transcript row returned by the insert
        fake_transcript = {
            "id": str(uuid4()),
            "user_id": str(uid),
            "encrypted_text": "",
            "encryption_iv": "",
            "encryption_auth_tag": "",
            "encrypted_enhanced_text": "",
            "enhanced_iv": "",
            "enhanced_auth_tag": "",
            "is_encrypted": True,
            "audio_url": None,
            "audio_duration_seconds": None,
            "audio_file_size_bytes": 5000,
            "embedding": None,
            "is_deleted": False,
            "language": "en",
            "enhancement_status": None,
            "enhanced_at": None,
            "created_at": "2026-02-27T00:00:00+00:00",
            "updated_at": "2026-02-27T00:00:00+00:00",
        }

        # Build a supabase mock with table-aware routing
        insert_chain = MagicMock()
        insert_chain.execute.return_value = MagicMock(data=[fake_transcript])
        insert_chain.insert.return_value = insert_chain

        # users table: _resolve_internal_user_id needs .table("users").select("id").eq(...).limit(1).execute()
        users_chain = MagicMock()
        users_chain.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
            data=[{"id": str(uid)}]
        )

        rpc_chain = MagicMock()

        mock_sb = MagicMock()
        mock_sb.table.side_effect = lambda name: users_chain if name == "users" else insert_chain
        mock_sb.rpc.return_value = rpc_chain

        with (
            patch(
                "api.routers.transcripts._get_audio_storage_info",
                return_value=ample,
            ),
            patch(
                "api.routers.transcripts.get_supabase_client",
                return_value=mock_sb,
            ),
        ):
            # Omit audio_duration_seconds so the S3 presigned-URL branch is skipped
            resp = client.post(
                "/transcripts",
                json=_encrypted_transcript_payload("Hello", file_size_bytes=5000),
            )

        # Must not be a quota rejection or validation error
        assert resp.status_code not in (403, 422), (
            f"Unexpected status {resp.status_code}: {resp.json()}"
        )

        # RPC increment must have been called with the correct arguments
        mock_sb.rpc.assert_called_once_with(
            "increment_audio_storage",
            {"p_user_id": str(uid), "p_bytes": 5000},
        )

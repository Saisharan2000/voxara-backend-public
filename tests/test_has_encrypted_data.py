"""
Bug Regression Tests — has_encrypted_data (BUG-29)
Scenarios B1-B6 from directives/agent-qa/BUG_TEST_SCENARIO.md

Tests the GET /users/me endpoint's has_encrypted_data field,
which tells the frontend whether to show the passphrase restore modal.
"""

import pytest
from unittest.mock import MagicMock, patch
from uuid import UUID

from tests.api.conftest import TEST_USER_UUID


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

INTERNAL_USER_ID = "11111111-2222-3333-4444-555555555555"

def _make_user_row(**overrides):
    """Return a default users table row dict."""
    row = {
        "id": INTERNAL_USER_ID,
        "supabase_user_id": str(TEST_USER_UUID),
        "email": "test@test.com",
        "role": "user",
        "subscription_state": "active",
        "plan_id": "power",
        "cancel_at_period_end": False,
        "subscription_expires_at": None,
    }
    row.update(overrides)
    return row


def _build_supabase_mock(*, user_row=None, kn_count=0, tx_count=0, kn_raises=False, tx_raises=False):
    """
    Build a mock supabase admin client for GET /users/me.

    Args:
        user_row: users table row (None -> 404)
        kn_count: count of encrypted knowledge_nodes
        tx_count: count of encrypted transcripts
        kn_raises: if True, knowledge_nodes query raises Exception
        tx_raises: if True, transcripts query raises Exception
    """
    sb = MagicMock()

    # Track which table is being queried
    def _table(name):
        chain = MagicMock()

        if name == "users":
            user_result = MagicMock()
            user_result.data = [user_row] if user_row else []
            # Chain: .select(...).eq("supabase_user_id", ...).limit(1).execute()
            chain.select.return_value.eq.return_value.limit.return_value.execute.return_value = user_result

        elif name == "knowledge_nodes":
            if kn_raises:
                chain.select.return_value.eq.return_value.not_.is_.side_effect = Exception("DB error")
            else:
                kn_result = MagicMock()
                kn_result.count = kn_count
                # Chain: .select("id", count="exact", head=True).eq("user_id", ...).not_.is_("encrypted_content", "null").execute()
                chain.select.return_value.eq.return_value.not_.is_.return_value.execute.return_value = kn_result

        elif name == "transcripts":
            if tx_raises:
                chain.select.return_value.eq.return_value.not_.is_.side_effect = Exception("DB error")
            else:
                tx_result = MagicMock()
                tx_result.count = tx_count
                chain.select.return_value.eq.return_value.not_.is_.return_value.execute.return_value = tx_result

        return chain

    sb.table = MagicMock(side_effect=_table)
    return sb


def _get_client(supabase_mock):
    """Create a TestClient with auth bypassed and supabase mocked."""
    from api.app import create_app
    from api.dependencies import get_current_user_id
    from fastapi.testclient import TestClient

    app = create_app()
    app.dependency_overrides[get_current_user_id] = lambda: TEST_USER_UUID

    with patch("api.routers.users.get_supabase_admin", return_value=supabase_mock):
        with patch("api.routers.users.run_sync", side_effect=lambda fn, *a: fn(*a)):
            client = TestClient(app)
            yield client

    app.dependency_overrides.clear()


@pytest.fixture
def client_with_mock():
    """Parametric fixture builder — call with kwargs to configure mock."""
    def _build(**kwargs):
        sb = _build_supabase_mock(**kwargs)
        return _get_client(sb)
    return _build


# ---------------------------------------------------------------------------
# B1: User with encrypted knowledge nodes only
# ---------------------------------------------------------------------------
class TestB1EncryptedKnowledgeNodes:
    def test_encrypted_nodes_returns_true(self):
        sb = _build_supabase_mock(
            user_row=_make_user_row(),
            kn_count=3,  # has encrypted knowledge nodes
            tx_count=0,  # no encrypted transcripts
        )
        gen = _get_client(sb)
        client = next(gen)
        resp = client.get("/users/me")
        assert resp.status_code == 200
        assert resp.json()["has_encrypted_data"] is True


# ---------------------------------------------------------------------------
# B2: User with encrypted transcripts only (BUG-29 regression)
# ---------------------------------------------------------------------------
class TestB2EncryptedTranscriptsOnly:
    def test_encrypted_transcripts_returns_true(self):
        sb = _build_supabase_mock(
            user_row=_make_user_row(),
            kn_count=0,  # no encrypted knowledge nodes
            tx_count=5,  # has encrypted transcripts
        )
        gen = _get_client(sb)
        client = next(gen)
        resp = client.get("/users/me")
        assert resp.status_code == 200
        # BUG-29: originally only checked knowledge_nodes, not transcripts
        assert resp.json()["has_encrypted_data"] is True


# ---------------------------------------------------------------------------
# B3: User with both encrypted nodes and transcripts
# ---------------------------------------------------------------------------
class TestB3BothEncrypted:
    def test_both_encrypted_returns_true(self):
        sb = _build_supabase_mock(
            user_row=_make_user_row(),
            kn_count=2,
            tx_count=3,
        )
        gen = _get_client(sb)
        client = next(gen)
        resp = client.get("/users/me")
        assert resp.status_code == 200
        assert resp.json()["has_encrypted_data"] is True


# ---------------------------------------------------------------------------
# B4: User with no encrypted data
# ---------------------------------------------------------------------------
class TestB4NoEncryptedData:
    def test_plaintext_only_returns_false(self):
        sb = _build_supabase_mock(
            user_row=_make_user_row(),
            kn_count=0,
            tx_count=0,
        )
        gen = _get_client(sb)
        client = next(gen)
        resp = client.get("/users/me")
        assert resp.status_code == 200
        assert resp.json()["has_encrypted_data"] is False


# ---------------------------------------------------------------------------
# B5: Brand new user (no nodes or transcripts)
# ---------------------------------------------------------------------------
class TestB5BrandNewUser:
    def test_new_user_returns_false(self):
        sb = _build_supabase_mock(
            user_row=_make_user_row(),
            kn_count=0,
            tx_count=0,
        )
        gen = _get_client(sb)
        client = next(gen)
        resp = client.get("/users/me")
        assert resp.status_code == 200
        assert resp.json()["has_encrypted_data"] is False


# ---------------------------------------------------------------------------
# B6: Query failure fallback
# ---------------------------------------------------------------------------
class TestB6QueryFailureFallback:
    def test_db_error_defaults_to_false(self):
        sb = _build_supabase_mock(
            user_row=_make_user_row(),
            kn_raises=True,  # knowledge_nodes query fails
        )
        gen = _get_client(sb)
        client = next(gen)
        resp = client.get("/users/me")
        assert resp.status_code == 200
        # Safe default: false (don't trigger restore modal for possibly-new user)
        assert resp.json()["has_encrypted_data"] is False

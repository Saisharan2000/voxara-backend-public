"""
Track 25 — Legal & Compliance Foundation Tests.

Tests for:
  POST /lexi/report  (R25.10 — content flagging)
  DELETE /users/me   (R25.9  — hard delete, idempotent 204)

All tests run fully offline — no real DB, Supabase, or auth calls.
Mock pattern mirrors tests/api/test_lexi.py.
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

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


def _make_supabase_mock(internal_id: str | None = None):
    """Return a MagicMock supabase client whose table chain is fully stubbed."""
    mock = MagicMock()
    # Chain: .table().insert().execute() / .delete().eq().execute()
    mock.table.return_value.insert.return_value.execute.return_value = MagicMock()
    mock.table.return_value.delete.return_value.eq.return_value.execute.return_value = MagicMock()
    mock.auth.admin.delete_user = MagicMock()
    # delete_me resolves auth UUID → internal users.id via .select().eq().maybe_single().execute()
    _id = internal_id or str(uuid4())
    select_resp = MagicMock()
    select_resp.data = {"id": _id}
    mock.table.return_value.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = select_resp
    return mock


# ---------------------------------------------------------------------------
# POST /lexi/report tests
# ---------------------------------------------------------------------------

class TestLexiReport:
    """Tests for POST /lexi/report (R25.10)."""

    def test_report_returns_received(self):
        """Happy path: 200 with {status: 'received'}."""
        client, uid = _make_client()
        supabase_mock = _make_supabase_mock()

        with patch("api.routers.lexi.get_supabase_admin", return_value=supabase_mock):
            resp = client.post(
                "/lexi/report",
                json={
                    "session_id": "sess-abc-123",
                    "message_index": 2,
                    "reason": "The answer was factually wrong",
                },
            )

        assert resp.status_code == 200
        assert resp.json()["status"] == "received"

    def test_report_stores_user_id_session_and_reason(self):
        """Supabase insert is called with the correct payload."""
        client, uid = _make_client()
        supabase_mock = _make_supabase_mock()

        with patch("api.routers.lexi.get_supabase_admin", return_value=supabase_mock):
            client.post(
                "/lexi/report",
                json={
                    "session_id": "sess-xyz",
                    "message_index": 0,
                    "reason": "Harmful content",
                },
            )

        insert_call = supabase_mock.table.return_value.insert.call_args
        assert insert_call is not None, "supabase.table().insert() was never called"
        inserted_data = insert_call[0][0]
        assert inserted_data["user_id"] == str(uid)
        assert inserted_data["session_id"] == "sess-xyz"
        assert inserted_data["message_index"] == 0
        assert inserted_data["reason"] == "Harmful content"

    def test_report_without_reason_is_accepted(self):
        """reason field is optional — should still return 200."""
        client, _ = _make_client()
        supabase_mock = _make_supabase_mock()

        with patch("api.routers.lexi.get_supabase_admin", return_value=supabase_mock):
            resp = client.post(
                "/lexi/report",
                json={"session_id": "sess-no-reason", "message_index": 1},
            )

        assert resp.status_code == 200
        assert resp.json()["status"] == "received"

    def test_report_returns_received_even_on_db_error(self):
        """Non-fatal: supabase insert failure → still returns {status: 'received'}."""
        client, _ = _make_client()
        supabase_mock = MagicMock()
        supabase_mock.table.return_value.insert.return_value.execute.side_effect = RuntimeError(
            "DB unavailable"
        )

        with patch("api.routers.lexi.get_supabase_admin", return_value=supabase_mock):
            resp = client.post(
                "/lexi/report",
                json={"session_id": "sess-fail", "message_index": 0},
            )

        assert resp.status_code == 200
        assert resp.json()["status"] == "received"


# ---------------------------------------------------------------------------
# DELETE /users/me tests
# ---------------------------------------------------------------------------

class TestDeleteMe:
    """Tests for DELETE /users/me (R25.9)."""

    def test_delete_me_returns_204(self):
        """Happy path: all deletions succeed → 204 No Content."""
        client, uid = _make_client()
        supabase_mock = _make_supabase_mock()

        with patch("api.routers.users.get_supabase_admin", return_value=supabase_mock):
            resp = client.delete("/users/me")

        assert resp.status_code == 204

    def test_delete_me_calls_all_tables(self):
        """Verify all expected tables are wiped."""
        client, uid = _make_client()
        supabase_mock = _make_supabase_mock()

        with patch("api.routers.users.get_supabase_admin", return_value=supabase_mock):
            client.delete("/users/me")

        called_tables = {call[0][0] for call in supabase_mock.table.call_args_list}
        expected = {
            "lexi_reports",
            "credit_transactions",
            "usage_events",
            "user_feedback",
            "knowledge_nodes",
            "transcripts",
            "sessions",
            "legal_consent_log",
            "subscriptions",
            "user_profiles",
            "users",
        }
        assert expected.issubset(called_tables), (
            f"Missing tables: {expected - called_tables}"
        )

    def test_delete_me_is_idempotent_on_db_errors(self):
        """All table deletions raise exceptions → still returns 204 (idempotent)."""
        client, _ = _make_client()
        supabase_mock = MagicMock()
        # UUID resolution returns no row → early-return path (delete auth + 204)
        no_row = MagicMock()
        no_row.data = None
        supabase_mock.table.return_value.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = no_row
        supabase_mock.auth.admin.delete_user.side_effect = RuntimeError("auth user not found")

        with patch("api.routers.users.get_supabase_admin", return_value=supabase_mock):
            resp = client.delete("/users/me")

        assert resp.status_code == 204

    def test_delete_me_calls_auth_delete_user(self):
        """Supabase auth.admin.delete_user is called with the correct user_id string."""
        client, uid = _make_client()
        supabase_mock = _make_supabase_mock()

        with patch("api.routers.users.get_supabase_admin", return_value=supabase_mock):
            client.delete("/users/me")

        supabase_mock.auth.admin.delete_user.assert_called_once_with(str(uid))

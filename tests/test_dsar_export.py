"""
Tests for GET /users/me/export — P1-A1-034 DSAR Data Export (GDPR Art. 15 + 20)
"""

import time
from collections import defaultdict
from unittest.mock import MagicMock, patch
from uuid import UUID

from tests.api.conftest import TEST_USER_UUID

INTERNAL_USER_ID = "11111111-2222-3333-4444-555555555555"
OTHER_USER_ID = "99999999-8888-7777-6666-555544443333"


def _make_user_row():
    return {"id": INTERNAL_USER_ID, "supabase_user_id": str(TEST_USER_UUID)}


def _make_account_row():
    return {
        "id": INTERNAL_USER_ID,
        "email": "test@example.com",
        "full_name": "Test User",
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
        "last_login_at": None,
        "is_active": True,
        "subscription_state": "free",
        "plan_id": "free",
        "cancel_at_period_end": False,
        "subscription_expires_at": None,
        "role": "user",
        "audio_storage_bytes": 0,
        "legal_consent_version": "1.0",
        "consent_timestamp": None,
    }


def _make_transcript(tid="aaaa-1111", encrypted=False):
    row = {
        "id": tid,
        "session_id": None,
        "raw_text": "hello world",
        "edited_text": None,
        "word_count": 2,
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
        "version": 1,
        "edit_history": None,
        "audio_url": None,
        "audio_duration_seconds": 10,
        "audio_file_size_bytes": 1024,
        "language": "en",
        "enhanced_transcript": None,
        "enhancement_status": None,
        "enhanced_at": None,
        "bookmarks": None,
        "extraction_status": None,
        "encrypted_text": None,
        "encryption_iv": None,
        "encryption_auth_tag": None,
        "encrypted_enhanced_text": None,
        "enhanced_iv": None,
        "enhanced_auth_tag": None,
        "is_encrypted": encrypted,
        "encryption_key_fingerprint": None,
    }
    if encrypted:
        row["encrypted_text"] = "\\x0102030405"
        row["encryption_iv"] = "\\xaabbccdd"
        row["encryption_auth_tag"] = "\\xeeff0011"
    return row


def _make_knowledge_node(nid="bbbb-2222"):
    return {
        "id": nid,
        "title": "Test node",
        "content": "some content",
        "node_type": "note",
        "source_transcript_id": None,
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
        "encrypted_content": None,
        "content_iv": None,
        "content_auth_tag": None,
        "encryption_iv": None,
        "encryption_auth_tag": None,
        "is_encrypted": False,
        "encryption_key_fingerprint": None,
    }


def _build_export_mock(*, user_exists=True, transcripts=None, nodes=None,
                        consent=None, sessions=None, prefs=None,
                        profile=None, subscriptions=None):
    sb = MagicMock()
    users_call_count = {"n": 0}

    def _table(name):
        chain = MagicMock()

        if name == "users":
            users_call_count["n"] += 1
            result = MagicMock()
            if users_call_count["n"] == 1:
                result.data = _make_user_row() if user_exists else None
            else:
                result.data = _make_account_row() if user_exists else None
            chain.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = result

        elif name == "transcripts":
            result = MagicMock()
            result.data = transcripts if transcripts is not None else []
            chain.select.return_value.eq.return_value.execute.return_value = result

        elif name == "knowledge_nodes":
            result = MagicMock()
            result.data = nodes if nodes is not None else []
            chain.select.return_value.eq.return_value.execute.return_value = result

        elif name == "consent_signatures":
            result = MagicMock()
            result.data = consent if consent is not None else []
            chain.select.return_value.eq.return_value.execute.return_value = result

        elif name == "sessions":
            result = MagicMock()
            result.data = sessions if sessions is not None else []
            chain.select.return_value.eq.return_value.execute.return_value = result

        elif name == "user_preferences":
            result = MagicMock()
            result.data = prefs if prefs is not None else []
            chain.select.return_value.eq.return_value.execute.return_value = result

        elif name == "user_profiles":
            result = MagicMock()
            result.data = profile if profile is not None else []
            chain.select.return_value.eq.return_value.execute.return_value = result

        elif name == "subscriptions":
            result = MagicMock()
            result.data = subscriptions if subscriptions is not None else []
            chain.select.return_value.eq.return_value.execute.return_value = result

        return chain

    sb.table = MagicMock(side_effect=_table)
    return sb


def _get_client(sb):
    from api.app import create_app
    from api.dependencies import get_current_user_id
    from fastapi.testclient import TestClient

    app = create_app()
    app.dependency_overrides[get_current_user_id] = lambda: TEST_USER_UUID

    with patch("api.routers.users.get_supabase_admin", return_value=sb):
        with patch("api.routers.users.run_sync", side_effect=lambda fn, *a: fn(*a)):
            with patch("api.routers.users._export_timestamps", defaultdict(float)):
                yield TestClient(app)

    app.dependency_overrides.clear()


class TestDsarExportEndpoint:

    def test_returns_full_export(self):
        tx = [_make_transcript()]
        kn = [_make_knowledge_node()]
        sb = _build_export_mock(transcripts=tx, nodes=kn)
        for client in _get_client(sb):
            resp = client.get("/users/me/export")
            assert resp.status_code == 200
            body = resp.json()
            assert body["export_version"] == "1.0"
            assert "exported_at" in body
            assert body["user_id"] == INTERNAL_USER_ID
            data = body["data"]
            assert data["account"]["email"] == "test@example.com"
            assert len(data["transcripts"]) == 1
            assert len(data["knowledge_nodes"]) == 1
            assert data["transcripts"][0]["raw_text"] == "hello world"

    def test_empty_account_returns_empty_lists(self):
        sb = _build_export_mock()
        for client in _get_client(sb):
            resp = client.get("/users/me/export")
            assert resp.status_code == 200
            data = resp.json()["data"]
            assert data["transcripts"] == []
            assert data["knowledge_nodes"] == []
            assert data["consent_records"] == []
            assert data["sessions"] == []
            assert data["subscriptions"] == []

    def test_user_not_found_returns_404(self):
        sb = _build_export_mock(user_exists=False)
        for client in _get_client(sb):
            resp = client.get("/users/me/export")
            assert resp.status_code == 404

    def test_rate_limit_blocks_second_request(self):
        """Pre-seed the rate limiter so the request is rejected."""
        import time as _time
        from api.routers.users import EXPORT_RATE_LIMIT_SECONDS

        sb = _build_export_mock()
        uid_str = str(TEST_USER_UUID)
        recent_ts = defaultdict(float, {uid_str: _time.monotonic()})

        from api.app import create_app
        from api.dependencies import get_current_user_id
        from fastapi.testclient import TestClient

        app = create_app()
        app.dependency_overrides[get_current_user_id] = lambda: TEST_USER_UUID

        with patch("api.routers.users.get_supabase_admin", return_value=sb):
            with patch("api.routers.users.run_sync", side_effect=lambda fn, *a: fn(*a)):
                with patch("api.routers.users._export_timestamps", recent_ts):
                    client = TestClient(app)
                    resp = client.get("/users/me/export")
                    assert resp.status_code == 429
                    assert "rate limit" in resp.json()["detail"].lower()

        app.dependency_overrides.clear()

    def test_bytea_fields_converted_to_base64(self):
        tx = [_make_transcript(encrypted=True)]
        sb = _build_export_mock(transcripts=tx)
        for client in _get_client(sb):
            resp = client.get("/users/me/export")
            assert resp.status_code == 200
            t = resp.json()["data"]["transcripts"][0]
            assert t["is_encrypted"] is True
            assert t["encrypted_text"] == "AQIDBAU="
            assert t["encryption_iv"] == "qrvM3Q=="
            assert t["encryption_auth_tag"] == "7v8AEQ=="

    def test_export_user_id_matches_authenticated_user(self):
        """The export must belong to the authenticated user, not another."""
        sb = _build_export_mock(transcripts=[_make_transcript()])
        for client in _get_client(sb):
            resp = client.get("/users/me/export")
            assert resp.status_code == 200
            body = resp.json()
            assert body["user_id"] == INTERNAL_USER_ID
            assert body["data"]["account"]["id"] == INTERNAL_USER_ID

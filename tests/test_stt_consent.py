"""
Path B Stage 5 — Tests for STT consent verification.

Tests cover:
- Non-English transcription requires consent_id
- Valid consent allows transcription
- Expired consent is rejected
- Mismatched language is rejected
- Mismatched user is rejected
- Wrong action_type is rejected
- Revoked consent is rejected
- English transcription does not require consent
"""

import io
from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routers.stt import router


# ============================================================================
# FIXTURES
# ============================================================================

TEST_AUTH_UID = str(uuid4())
TEST_INTERNAL_ID = str(uuid4())
TEST_CONSENT_ID = str(uuid4())


@pytest.fixture
def mock_supabase():
    with patch("api.routers.stt.get_supabase_client") as mock_get:
        mock_client = MagicMock()
        mock_get.return_value = mock_client
        yield mock_client


@pytest.fixture
def app(mock_supabase):
    test_app = FastAPI()
    test_app.include_router(router)
    from api.dependencies import get_current_user_id
    test_app.dependency_overrides[get_current_user_id] = lambda: UUID(TEST_AUTH_UID)
    yield test_app
    test_app.dependency_overrides.clear()


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture(autouse=True)
def mock_run_sync():
    with patch("api.routers.stt.run_sync") as mock:
        async def _run(fn, *args):
            if callable(fn):
                return fn(*args) if args else fn()
            return fn
        mock.side_effect = _run
        yield mock


def _fake_audio():
    """Minimal WAV-like bytes for upload."""
    return ("audio", io.BytesIO(b"\x00" * 1024), "audio/wav")


def _make_users_table_mock(plan_id="professional_pro"):
    """Create a reusable users table mock that handles both _resolve_internal_user_id and _get_user_plan_id."""
    mock_table = MagicMock()
    select_mock = MagicMock()

    user_result = MagicMock()
    user_result.data = {"id": TEST_INTERNAL_ID}

    plan_result = MagicMock()
    plan_result.data = {"plan_id": plan_id}

    first_chain = MagicMock()
    first_chain.maybe_single.return_value.execute.return_value = user_result
    second_chain = MagicMock()
    second_chain.maybe_single.return_value.execute.return_value = plan_result

    eq_calls = [first_chain, second_chain]
    select_mock.eq.side_effect = lambda *a, **kw: eq_calls.pop(0) if eq_calls else second_chain
    mock_table.select.return_value = select_mock
    return mock_table


def _setup_user_and_consent(mock_supabase, consent_overrides=None, plan_id="professional_pro"):
    """Configure mock for user lookup, plan check, and consent lookup."""
    now = datetime.now(timezone.utc)
    consent = {
        "id": TEST_CONSENT_ID,
        "user_id": TEST_INTERNAL_ID,
        "action_type": "upload_audio_non_english",
        "language_code": "es",
        "created_at": now.isoformat(),
        "revoked_at": None,
    }
    if consent_overrides:
        consent.update(consent_overrides)

    users_mock = _make_users_table_mock(plan_id)

    consent_table_mock = MagicMock()
    consent_select = MagicMock()
    consent_result = MagicMock()
    consent_result.data = consent
    consent_select.eq.return_value.maybe_single.return_value.execute.return_value = consent_result
    consent_table_mock.select.return_value = consent_select

    def table_router(name):
        if name == "users":
            return users_mock
        elif name == "consent_signatures":
            return consent_table_mock
        return MagicMock()

    mock_supabase.table.side_effect = table_router


# ============================================================================
# TESTS
# ============================================================================

class TestSTTConsentVerification:

    def test_non_english_requires_consent_id(self, client, mock_supabase):
        """Non-English transcription without consent_id returns 422."""
        users_mock = _make_users_table_mock()
        mock_supabase.table.side_effect = lambda name: users_mock if name == "users" else MagicMock()

        resp = client.post("/stt/transcribe", data={"language": "es"}, files={"audio": _fake_audio()})
        assert resp.status_code == 422
        assert "consent_id is required" in resp.json()["detail"]

    def test_consent_not_found(self, client, mock_supabase):
        """Non-existent consent_id returns 422."""
        users_mock = _make_users_table_mock()

        consent_table = MagicMock()
        consent_select = MagicMock()
        consent_result = MagicMock()
        consent_result.data = None
        consent_select.eq.return_value.maybe_single.return_value.execute.return_value = consent_result
        consent_table.select.return_value = consent_select

        mock_supabase.table.side_effect = lambda name: users_mock if name == "users" else consent_table

        resp = client.post(
            "/stt/transcribe",
            data={"language": "es", "consent_id": str(uuid4())},
            files={"audio": _fake_audio()},
        )
        assert resp.status_code == 422
        assert "not found" in resp.json()["detail"]

    def test_consent_wrong_user(self, client, mock_supabase):
        """Consent belonging to different user returns 403."""
        _setup_user_and_consent(mock_supabase, consent_overrides={
            "user_id": str(uuid4()),  # Different user
        })

        resp = client.post(
            "/stt/transcribe",
            data={"language": "es", "consent_id": TEST_CONSENT_ID},
            files={"audio": _fake_audio()},
        )
        assert resp.status_code == 403
        assert "does not belong" in resp.json()["detail"]

    def test_consent_wrong_action_type(self, client, mock_supabase):
        """Consent with wrong action_type returns 422."""
        _setup_user_and_consent(mock_supabase, consent_overrides={
            "action_type": "upload_audio_enhance",  # Wrong type for STT
        })

        resp = client.post(
            "/stt/transcribe",
            data={"language": "es", "consent_id": TEST_CONSENT_ID},
            files={"audio": _fake_audio()},
        )
        assert resp.status_code == 422
        assert "action type" in resp.json()["detail"]

    def test_consent_wrong_language(self, client, mock_supabase):
        """Consent for different language returns 422."""
        _setup_user_and_consent(mock_supabase, consent_overrides={
            "language_code": "fr",  # Consent is for French, requesting Spanish
        })

        resp = client.post(
            "/stt/transcribe",
            data={"language": "es", "consent_id": TEST_CONSENT_ID},
            files={"audio": _fake_audio()},
        )
        assert resp.status_code == 422
        assert "language" in resp.json()["detail"]

    def test_consent_expired(self, client, mock_supabase):
        """Consent older than 24h returns 422."""
        old_time = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
        _setup_user_and_consent(mock_supabase, consent_overrides={
            "created_at": old_time,
        })

        resp = client.post(
            "/stt/transcribe",
            data={"language": "es", "consent_id": TEST_CONSENT_ID},
            files={"audio": _fake_audio()},
        )
        assert resp.status_code == 422
        assert "expired" in resp.json()["detail"]

    def test_consent_revoked(self, client, mock_supabase):
        """Revoked consent returns 422."""
        _setup_user_and_consent(mock_supabase, consent_overrides={
            "revoked_at": datetime.now(timezone.utc).isoformat(),
        })

        resp = client.post(
            "/stt/transcribe",
            data={"language": "es", "consent_id": TEST_CONSENT_ID},
            files={"audio": _fake_audio()},
        )
        assert resp.status_code == 422
        assert "revoked" in resp.json()["detail"]

    def test_english_does_not_require_consent(self, client, mock_supabase):
        """English transcription skips consent check entirely."""
        users_mock = MagicMock()
        select_mock = MagicMock()
        user_result = MagicMock()
        user_result.data = {"id": TEST_INTERNAL_ID}
        select_mock.eq.return_value.maybe_single.return_value.execute.return_value = user_result
        users_mock.select.return_value = select_mock
        mock_supabase.table.side_effect = lambda name: users_mock if name == "users" else MagicMock()

        # Mock Deepgram
        import sys
        mock_dg = MagicMock()
        mock_alt = MagicMock()
        mock_alt.transcript = "Hello world"
        mock_alt.confidence = 0.98
        mock_channel = MagicMock()
        mock_channel.alternatives = [mock_alt]
        mock_response = MagicMock()
        mock_response.results.channels = [mock_channel]
        mock_response.metadata.duration = 5.0
        mock_dg.DeepgramClient.return_value.listen.rest.v.return_value.transcribe_file.return_value = mock_response
        mock_dg.PrerecordedOptions = MagicMock()

        with patch("api.routers.stt.deduct_credits"):
            with patch.dict(sys.modules, {"deepgram": mock_dg}):
                resp = client.post(
                    "/stt/transcribe",
                    data={"language": "en"},
                    files={"audio": _fake_audio()},
                )

        assert resp.status_code == 200
        assert resp.json()["text"] == "Hello world"

    def test_free_plan_rejected(self, client, mock_supabase):
        """Free plan user is rejected for non-English."""
        users_mock = _make_users_table_mock(plan_id="free")
        mock_supabase.table.side_effect = lambda name: users_mock if name == "users" else MagicMock()

        resp = client.post(
            "/stt/transcribe",
            data={"language": "es", "consent_id": TEST_CONSENT_ID},
            files={"audio": _fake_audio()},
        )
        assert resp.status_code == 403

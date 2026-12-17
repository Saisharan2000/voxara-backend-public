"""
Path B Stage 4 — Tests for consent-gated cloud enhance endpoints.

Tests cover:
- POST /transcripts/{id}/enhance/upload-url (consent verification, presigned URL)
- POST /transcripts/{id}/enhance (Deepgram processing, S3 cleanup, credit handling)
"""

import base64
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routers.transcripts import router


# ============================================================================
# FIXTURES
# ============================================================================

TEST_AUTH_UID = str(uuid4())
TEST_INTERNAL_ID = str(uuid4())
TEST_TRANSCRIPT_ID = str(uuid4())
TEST_CONSENT_ID = str(uuid4())


def _mock_table(mock_client, table_name):
    """Return the mock table chain for a given table name."""
    return mock_client.table(table_name)


@pytest.fixture
def mock_supabase():
    """Mock get_supabase_client for transcripts router."""
    with patch("api.routers.transcripts.get_supabase_client") as mock_get:
        mock_client = MagicMock()
        mock_get.return_value = mock_client
        yield mock_client


@pytest.fixture
def mock_s3():
    """Mock S3Service."""
    s3 = MagicMock()
    s3.generate_upload_url.return_value = {
        "url": "https://s3.amazonaws.com/bucket",
        "fields": {"key": f"temp/{TEST_INTERNAL_ID}/abc/enhance.wav", "policy": "xxx"},
        "key": f"temp/{TEST_INTERNAL_ID}/abc/enhance.wav",
        "expires_in": 3600,
        "max_size_bytes": 104857600,
    }
    s3.check_file_exists.return_value = True
    s3.download_file_bytes.return_value = b"fake-wav-audio-data"
    s3.delete_file.return_value = True
    return s3


@pytest.fixture
def app(mock_supabase, mock_s3):
    """Create test FastAPI app with auth and dependency overrides."""
    test_app = FastAPI()
    test_app.include_router(router)

    from api.dependencies import get_current_user_id
    from api.routers.transcripts import get_s3_service

    test_app.dependency_overrides[get_current_user_id] = lambda: UUID(TEST_AUTH_UID)
    test_app.dependency_overrides[get_s3_service] = lambda: mock_s3

    yield test_app
    test_app.dependency_overrides.clear()


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture(autouse=True)
def mock_run_sync():
    """Make run_sync execute synchronously."""
    with patch("api.routers.transcripts.run_sync") as mock:
        async def _run(fn, *args):
            if callable(fn):
                return fn(*args) if args else fn()
            return fn
        mock.side_effect = _run
        yield mock


@pytest.fixture(autouse=True)
def mock_credits():
    """Mock credit functions to always succeed."""
    with patch("api.routers.transcripts.assert_sufficient_credits"), \
         patch("api.routers.transcripts.deduct_credits"), \
         patch("api.routers.transcripts.refund_credits"):
        yield


def _setup_transcript_lookup(mock_supabase, transcript_data=None):
    """Configure mock for transcript lookup (select + eq + eq + eq + execute)."""
    data = transcript_data or {
        "id": TEST_TRANSCRIPT_ID,
        "user_id": TEST_INTERNAL_ID,
        "raw_text": "hello world",
        "edited_text": "hello world",
        "audio_url": None,
        "language": "en",
        "enhancement_status": None,
        "is_deleted": False,
    }
    result = MagicMock()
    result.data = [data]
    # Chain: table("transcripts").select("*").eq(id).eq(user_id).eq(is_deleted).execute()
    mock_supabase.table.return_value.select.return_value \
        .eq.return_value.eq.return_value.eq.return_value \
        .execute.return_value = result
    # Also support maybe_single variant (used by upload-url)
    maybe_result = MagicMock()
    maybe_result.data = data
    mock_supabase.table.return_value.select.return_value \
        .eq.return_value.eq.return_value.eq.return_value \
        .maybe_single.return_value.execute.return_value = maybe_result
    return data


def _setup_user_lookup(mock_supabase, plan_id="student_pro"):
    """Configure mock for _resolve_internal_user_id and plan lookup."""
    # _resolve_internal_user_id: table('users').select('id').eq(supabase_user_id).limit(1).execute()
    user_result = MagicMock()
    user_result.data = [{"id": TEST_INTERNAL_ID}]
    mock_supabase.table.return_value.select.return_value \
        .eq.return_value.limit.return_value.execute.return_value = user_result
    # Plan lookup: table('users').select('plan_id').eq(id).maybe_single().execute()
    plan_result = MagicMock()
    plan_result.data = {"plan_id": plan_id}
    mock_supabase.table.return_value.select.return_value \
        .eq.return_value.maybe_single.return_value.execute.return_value = plan_result


def _setup_consent_lookup(mock_supabase, found=True, action_type="upload_audio_enhance", subject_id=None):
    """Configure mock for consent_signatures lookup."""
    consent_result = MagicMock()
    if found:
        consent_result.data = {
            "id": TEST_CONSENT_ID,
            "action_type": action_type,
            "subject_id": subject_id or TEST_TRANSCRIPT_ID,
        }
    else:
        consent_result.data = None
    # This gets returned by the second table() call in upload-url
    # Since all table() calls return the same mock chain, we need to configure carefully
    # The upload-url endpoint makes multiple table() calls so we use side_effect
    return consent_result


# ============================================================================
# UPLOAD URL TESTS
# ============================================================================

class TestEnhanceUploadUrl:

    def test_valid_upload_url_request(self, client, mock_supabase, mock_s3):
        """Valid consent + transcript returns presigned upload URL."""
        # Setup: user exists, transcript exists, consent exists
        _setup_user_lookup(mock_supabase)

        # For upload-url, we need: transcript lookup (maybe_single), consent lookup (maybe_single), update
        transcript_result = MagicMock()
        transcript_result.data = {"id": TEST_TRANSCRIPT_ID, "enhancement_status": None}

        consent_result = MagicMock()
        consent_result.data = {
            "id": TEST_CONSENT_ID,
            "action_type": "upload_audio_enhance",
            "subject_id": TEST_TRANSCRIPT_ID,
        }

        update_result = MagicMock()
        update_result.data = [{"id": TEST_TRANSCRIPT_ID}]

        # Configure table() to return different results based on call order
        call_count = {"n": 0}
        original_table = mock_supabase.table

        def table_router(name):
            call_count["n"] += 1
            mock_chain = MagicMock()
            if name == "users":
                user_result = MagicMock()
                user_result.data = [{"id": TEST_INTERNAL_ID}]
                mock_chain.select.return_value.eq.return_value.limit.return_value.execute.return_value = user_result
            elif name == "transcripts":
                mock_chain.select.return_value.eq.return_value.eq.return_value \
                    .eq.return_value.maybe_single.return_value.execute.return_value = transcript_result
                mock_chain.update.return_value.eq.return_value.execute.return_value = update_result
            elif name == "consent_signatures":
                mock_chain.select.return_value.eq.return_value \
                    .eq.return_value.maybe_single.return_value.execute.return_value = consent_result
            return mock_chain

        mock_supabase.table.side_effect = table_router

        resp = client.post(
            f"/transcripts/{TEST_TRANSCRIPT_ID}/enhance/upload-url",
            json={"consent_id": TEST_CONSENT_ID, "content_type": "audio/x-wav"},
        )

        assert resp.status_code == 200
        data = resp.json()
        assert "upload_url" in data
        assert "upload_fields" in data
        assert "s3_key" in data
        assert data["expires_in"] > 0

    def test_missing_consent(self, client, mock_supabase):
        """Request with non-existent consent_id returns 422."""

        def table_router(name):
            mock_chain = MagicMock()
            if name == "users":
                user_result = MagicMock()
                user_result.data = [{"id": TEST_INTERNAL_ID}]
                mock_chain.select.return_value.eq.return_value.limit.return_value.execute.return_value = user_result
            elif name == "transcripts":
                tx_result = MagicMock()
                tx_result.data = {"id": TEST_TRANSCRIPT_ID, "enhancement_status": None}
                mock_chain.select.return_value.eq.return_value.eq.return_value \
                    .eq.return_value.maybe_single.return_value.execute.return_value = tx_result
            elif name == "consent_signatures":
                consent_result = MagicMock()
                consent_result.data = None
                mock_chain.select.return_value.eq.return_value \
                    .eq.return_value.maybe_single.return_value.execute.return_value = consent_result
            return mock_chain

        mock_supabase.table.side_effect = table_router

        resp = client.post(
            f"/transcripts/{TEST_TRANSCRIPT_ID}/enhance/upload-url",
            json={"consent_id": str(uuid4()), "content_type": "audio/x-wav"},
        )

        assert resp.status_code == 422
        assert "Consent record not found" in resp.json()["detail"]

    def test_wrong_action_type(self, client, mock_supabase):
        """Consent with wrong action_type returns 422."""

        def table_router(name):
            mock_chain = MagicMock()
            if name == "users":
                user_result = MagicMock()
                user_result.data = [{"id": TEST_INTERNAL_ID}]
                mock_chain.select.return_value.eq.return_value.limit.return_value.execute.return_value = user_result
            elif name == "transcripts":
                tx_result = MagicMock()
                tx_result.data = {"id": TEST_TRANSCRIPT_ID, "enhancement_status": None}
                mock_chain.select.return_value.eq.return_value.eq.return_value \
                    .eq.return_value.maybe_single.return_value.execute.return_value = tx_result
            elif name == "consent_signatures":
                consent_result = MagicMock()
                consent_result.data = {
                    "id": TEST_CONSENT_ID,
                    "action_type": "upload_audio_non_english",  # wrong type
                    "subject_id": TEST_TRANSCRIPT_ID,
                }
                mock_chain.select.return_value.eq.return_value \
                    .eq.return_value.maybe_single.return_value.execute.return_value = consent_result
            return mock_chain

        mock_supabase.table.side_effect = table_router

        resp = client.post(
            f"/transcripts/{TEST_TRANSCRIPT_ID}/enhance/upload-url",
            json={"consent_id": TEST_CONSENT_ID, "content_type": "audio/x-wav"},
        )

        assert resp.status_code == 422
        assert "action_type" in resp.json()["detail"]

    def test_subject_id_mismatch(self, client, mock_supabase):
        """Consent for different transcript returns 422."""
        wrong_transcript_id = str(uuid4())

        def table_router(name):
            mock_chain = MagicMock()
            if name == "users":
                user_result = MagicMock()
                user_result.data = [{"id": TEST_INTERNAL_ID}]
                mock_chain.select.return_value.eq.return_value.limit.return_value.execute.return_value = user_result
            elif name == "transcripts":
                tx_result = MagicMock()
                tx_result.data = {"id": TEST_TRANSCRIPT_ID, "enhancement_status": None}
                mock_chain.select.return_value.eq.return_value.eq.return_value \
                    .eq.return_value.maybe_single.return_value.execute.return_value = tx_result
            elif name == "consent_signatures":
                consent_result = MagicMock()
                consent_result.data = {
                    "id": TEST_CONSENT_ID,
                    "action_type": "upload_audio_enhance",
                    "subject_id": wrong_transcript_id,  # mismatch
                }
                mock_chain.select.return_value.eq.return_value \
                    .eq.return_value.maybe_single.return_value.execute.return_value = consent_result
            return mock_chain

        mock_supabase.table.side_effect = table_router

        resp = client.post(
            f"/transcripts/{TEST_TRANSCRIPT_ID}/enhance/upload-url",
            json={"consent_id": TEST_CONSENT_ID, "content_type": "audio/x-wav"},
        )

        assert resp.status_code == 422
        assert "subject_id" in resp.json()["detail"]

    def test_enhancement_already_processing(self, client, mock_supabase):
        """Transcript with enhancement_status=processing returns 409."""

        def table_router(name):
            mock_chain = MagicMock()
            if name == "users":
                user_result = MagicMock()
                user_result.data = [{"id": TEST_INTERNAL_ID}]
                mock_chain.select.return_value.eq.return_value.limit.return_value.execute.return_value = user_result
            elif name == "transcripts":
                tx_result = MagicMock()
                tx_result.data = {"id": TEST_TRANSCRIPT_ID, "enhancement_status": "processing"}
                mock_chain.select.return_value.eq.return_value.eq.return_value \
                    .eq.return_value.maybe_single.return_value.execute.return_value = tx_result
            return mock_chain

        mock_supabase.table.side_effect = table_router

        resp = client.post(
            f"/transcripts/{TEST_TRANSCRIPT_ID}/enhance/upload-url",
            json={"consent_id": TEST_CONSENT_ID, "content_type": "audio/x-wav"},
        )

        assert resp.status_code == 409

    def test_transcript_not_found(self, client, mock_supabase):
        """Non-existent transcript returns 404."""

        def table_router(name):
            mock_chain = MagicMock()
            if name == "users":
                user_result = MagicMock()
                user_result.data = [{"id": TEST_INTERNAL_ID}]
                mock_chain.select.return_value.eq.return_value.limit.return_value.execute.return_value = user_result
            elif name == "transcripts":
                tx_result = MagicMock()
                tx_result.data = None
                mock_chain.select.return_value.eq.return_value.eq.return_value \
                    .eq.return_value.maybe_single.return_value.execute.return_value = tx_result
            return mock_chain

        mock_supabase.table.side_effect = table_router

        resp = client.post(
            f"/transcripts/{str(uuid4())}/enhance/upload-url",
            json={"consent_id": TEST_CONSENT_ID, "content_type": "audio/x-wav"},
        )

        assert resp.status_code == 404


# ============================================================================
# ENHANCE ENDPOINT TESTS
# ============================================================================

class TestEnhanceTranscript:

    def _setup_enhance_mocks(self, mock_supabase, mock_s3, audio_key="temp/abc/enhance.wav"):
        """Common setup for enhance tests."""
        transcript_data = {
            "id": TEST_TRANSCRIPT_ID,
            "user_id": TEST_INTERNAL_ID,
            "raw_text": "hello world",
            "edited_text": "hello world",
            "audio_url": audio_key,
            "language": "en",
            "enhancement_status": "pending",
            "is_deleted": False,
        }

        def table_router(name):
            mock_chain = MagicMock()
            if name == "users":
                # _resolve_internal_user_id
                user_result = MagicMock()
                user_result.data = [{"id": TEST_INTERNAL_ID}]
                mock_chain.select.return_value.eq.return_value.limit.return_value.execute.return_value = user_result
                # plan lookup
                plan_result = MagicMock()
                plan_result.data = {"plan_id": "student_pro"}
                mock_chain.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = plan_result
            elif name == "transcripts":
                # fetch transcript
                tx_result = MagicMock()
                tx_result.data = [transcript_data]
                mock_chain.select.return_value.eq.return_value.eq.return_value \
                    .eq.return_value.execute.return_value = tx_result
                # update
                update_result = MagicMock()
                update_result.data = [transcript_data]
                mock_chain.update.return_value.eq.return_value.execute.return_value = update_result
            return mock_chain

        mock_supabase.table.side_effect = table_router
        return transcript_data

    def test_enhance_with_s3_key(self, client, mock_supabase, mock_s3):
        """Stage 4 flow: enhance with audio_s3_key from upload-url."""
        import sys
        self._setup_enhance_mocks(mock_supabase, mock_s3)

        # Mock Deepgram — imported inside function body via `from deepgram import ...`
        mock_alt = MagicMock()
        mock_alt.transcript = "Enhanced hello world transcript"
        mock_alt.confidence = 0.95
        mock_channel = MagicMock()
        mock_channel.alternatives = [mock_alt]
        mock_dg_response = MagicMock()
        mock_dg_response.results.channels = [mock_channel]

        mock_dg_client = MagicMock()
        mock_dg_client.listen.rest.v.return_value.transcribe_file.return_value = mock_dg_response

        mock_deepgram_mod = MagicMock()
        mock_deepgram_mod.DeepgramClient.return_value = mock_dg_client

        with patch.dict(sys.modules, {"deepgram": mock_deepgram_mod}), \
             patch.dict("os.environ", {"DEEPGRAM_API_KEY": "test-key"}):
            resp = client.post(
                f"/transcripts/{TEST_TRANSCRIPT_ID}/enhance",
                json={"audio_s3_key": "temp/abc/enhance.wav"},
            )

        assert resp.status_code == 200
        data = resp.json()
        assert data["enhanced_text"] == "Enhanced hello world transcript"
        assert data["confidence"] == 0.95
        assert data["credits_deducted"] == 5

        # Verify S3 temp audio was deleted
        mock_s3.delete_file.assert_called_once_with("temp/abc/enhance.wav")

    def test_enhance_audio_not_found(self, client, mock_supabase, mock_s3):
        """Enhance with audio that doesn't exist in S3 returns 404."""
        self._setup_enhance_mocks(mock_supabase, mock_s3)
        mock_s3.check_file_exists.return_value = False

        resp = client.post(
            f"/transcripts/{TEST_TRANSCRIPT_ID}/enhance",
            json={"audio_s3_key": "temp/nonexistent.wav"},
        )

        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()

    def test_enhance_free_plan_rejected(self, client, mock_supabase, mock_s3):
        """FREE plan users get 403."""
        def table_router(name):
            mock_chain = MagicMock()
            if name == "users":
                user_result = MagicMock()
                user_result.data = [{"id": TEST_INTERNAL_ID}]
                mock_chain.select.return_value.eq.return_value.limit.return_value.execute.return_value = user_result
                plan_result = MagicMock()
                plan_result.data = {"plan_id": "free"}
                mock_chain.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = plan_result
            return mock_chain

        mock_supabase.table.side_effect = table_router

        resp = client.post(
            f"/transcripts/{TEST_TRANSCRIPT_ID}/enhance",
            json={"audio_s3_key": "temp/abc/enhance.wav"},
        )

        assert resp.status_code == 403
        assert "paid_plan_required" in str(resp.json()["detail"])

    def test_enhance_no_audio(self, client, mock_supabase, mock_s3):
        """Enhance without audio_s3_key and no audio_url returns 404."""
        transcript_data = {
            "id": TEST_TRANSCRIPT_ID,
            "user_id": TEST_INTERNAL_ID,
            "raw_text": "hello",
            "edited_text": "hello",
            "audio_url": None,
            "language": "en",
            "enhancement_status": None,
            "is_deleted": False,
        }

        def table_router(name):
            mock_chain = MagicMock()
            if name == "users":
                user_result = MagicMock()
                user_result.data = [{"id": TEST_INTERNAL_ID}]
                mock_chain.select.return_value.eq.return_value.limit.return_value.execute.return_value = user_result
                plan_result = MagicMock()
                plan_result.data = {"plan_id": "student_pro"}
                mock_chain.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = plan_result
            elif name == "transcripts":
                tx_result = MagicMock()
                tx_result.data = [transcript_data]
                mock_chain.select.return_value.eq.return_value.eq.return_value \
                    .eq.return_value.execute.return_value = tx_result
                mock_chain.update.return_value.eq.return_value.execute.return_value = MagicMock(data=[transcript_data])
            return mock_chain

        mock_supabase.table.side_effect = table_router

        resp = client.post(
            f"/transcripts/{TEST_TRANSCRIPT_ID}/enhance",
            json={},
        )

        assert resp.status_code == 404
        assert "Audio not available" in resp.json()["detail"]

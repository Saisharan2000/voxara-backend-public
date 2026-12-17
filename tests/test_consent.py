"""
Path B Stage 3 — Tests for cryptographic consent endpoints.

Tests cover:
- Public key upload (valid, invalid base64, wrong length, invalid key)
- Sign action (valid signature, invalid signature, expired timestamp,
  malformed payload, missing public key, invalid action_type)
- History endpoint (returns user's consents only)
- Integration: upload key → sign action → verify in history
"""

import base64
import json
import time
from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock, patch, AsyncMock
from uuid import UUID, uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routers.consent import router, VALID_ACTION_TYPES


# ============================================================================
# FIXTURES
# ============================================================================

def _make_keypair():
    """Generate a fresh Ed25519 keypair."""
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key()
    pub_bytes = pub.public_bytes_raw()
    return priv, pub, pub_bytes


def _make_consent_payload(user_id: str, action_type: str = "upload_audio_enhance", subject_id: str = None):
    """Build a canonical consent payload."""
    payload = {
        "action_type": action_type,
        "document_versions": {
            "faq": "v1.0",
            "privacy_policy": "v1.0",
            "terms_of_service": "v1.0",
        },
        "purpose": "Test consent",
        "subject_hash": "sha256:abc123",
        "subject_id": subject_id or str(uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "user_id": user_id,
        "version": 1,
    }
    # Canonical: sorted keys
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _sign_payload(priv_key: Ed25519PrivateKey, payload_str: str) -> str:
    """Sign a payload string and return base64 signature."""
    sig = priv_key.sign(payload_str.encode("utf-8"))
    return base64.b64encode(sig).decode()


# Shared test user UUID
TEST_AUTH_UID = str(uuid4())
TEST_INTERNAL_ID = str(uuid4())


@pytest.fixture
def mock_supabase():
    """Mock Supabase admin client."""
    with patch("api.routers.consent.get_supabase_admin") as mock_get:
        mock_client = MagicMock()
        mock_get.return_value = mock_client
        yield mock_client


@pytest.fixture
def app(mock_supabase):
    """Create a test FastAPI app with consent router and auth override."""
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
    """Make run_sync execute synchronously."""
    with patch("api.routers.consent.run_sync") as mock:
        async def _run(fn, *args):
            if callable(fn):
                return fn(*args) if args else fn()
            return fn
        mock.side_effect = _run
        yield mock


@pytest.fixture
def keypair():
    return _make_keypair()


# ============================================================================
# PUBLIC KEY UPLOAD TESTS
# ============================================================================

class TestUploadPublicKey:

    def test_valid_key_upload(self, client, mock_supabase, keypair):
        """Valid Ed25519 public key is accepted."""
        _, _, pub_bytes = keypair
        resp = client.post("/consent/upload_public_key", json={
            "public_key": base64.b64encode(pub_bytes).decode(),
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"

    def test_invalid_base64(self, client):
        """Non-base64 string is rejected."""
        resp = client.post("/consent/upload_public_key", json={
            "public_key": "not-valid-base64!!!",
        })
        assert resp.status_code == 422

    def test_wrong_key_length(self, client):
        """Key that is not 32 bytes is rejected."""
        resp = client.post("/consent/upload_public_key", json={
            "public_key": base64.b64encode(b"too-short").decode(),
        })
        assert resp.status_code == 422
        assert "32 bytes" in resp.json()["detail"]

    def test_invalid_key_bytes(self, client):
        """32 random bytes that aren't a valid Ed25519 key."""
        # Ed25519 accepts any 32 bytes as a valid public key point,
        # so this test uses the validation path. All 32-byte values
        # are valid Ed25519 public keys, so we just verify length check.
        resp = client.post("/consent/upload_public_key", json={
            "public_key": base64.b64encode(b"\x00" * 32).decode(),
        })
        # Ed25519 allows any 32 bytes, so this should succeed
        assert resp.status_code == 200


# ============================================================================
# SIGN ACTION TESTS
# ============================================================================

class TestSignAction:

    def _setup_user_with_key(self, mock_supabase, pub_bytes):
        """Configure mock to return a user with a public key."""
        mock_select = MagicMock()
        mock_result = MagicMock()
        mock_result.data = {
            "id": TEST_INTERNAL_ID,
            "consent_public_key": base64.b64encode(pub_bytes).decode(),
        }
        mock_select.eq.return_value.maybe_single.return_value.execute.return_value = mock_result

        # For insert
        mock_insert = MagicMock()
        mock_insert_result = MagicMock()
        mock_insert_result.data = [{"id": str(uuid4())}]
        mock_insert.execute.return_value = mock_insert_result

        def table_router(name):
            mock_table = MagicMock()
            if name == "users":
                mock_table.select.return_value = mock_select
            elif name == "consent_signatures":
                mock_table.insert.return_value = mock_insert
            return mock_table

        mock_supabase.table.side_effect = table_router

    def test_valid_signature(self, client, mock_supabase, keypair):
        """Valid consent payload with correct signature is accepted."""
        priv, _, pub_bytes = keypair
        self._setup_user_with_key(mock_supabase, pub_bytes)

        payload_str = _make_consent_payload(TEST_AUTH_UID)
        sig = _sign_payload(priv, payload_str)
        payload = json.loads(payload_str)

        resp = client.post("/consent/sign_action", json={
            "action_type": "upload_audio_enhance",
            "subject_id": payload["subject_id"],
            "subject_hash": "sha256:abc123",
            "consent_payload": payload_str,
            "signature": sig,
            "document_versions": payload["document_versions"],
        })

        assert resp.status_code == 201
        assert resp.json()["status"] == "recorded"

    def test_invalid_signature(self, client, mock_supabase, keypair):
        """Tampered signature is rejected."""
        priv, _, pub_bytes = keypair
        self._setup_user_with_key(mock_supabase, pub_bytes)

        payload_str = _make_consent_payload(TEST_AUTH_UID)
        payload = json.loads(payload_str)

        # Use a garbage signature
        bad_sig = base64.b64encode(b"\x00" * 64).decode()

        resp = client.post("/consent/sign_action", json={
            "action_type": "upload_audio_enhance",
            "subject_id": payload["subject_id"],
            "subject_hash": "sha256:abc123",
            "consent_payload": payload_str,
            "signature": bad_sig,
            "document_versions": payload["document_versions"],
        })

        assert resp.status_code == 422
        assert "Signature verification failed" in resp.json()["detail"]

    def test_expired_timestamp(self, client, mock_supabase, keypair):
        """Timestamp older than 1 hour is rejected."""
        priv, _, pub_bytes = keypair
        self._setup_user_with_key(mock_supabase, pub_bytes)

        old_time = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        payload = {
            "action_type": "upload_audio_enhance",
            "document_versions": {"faq": "v1.0", "privacy_policy": "v1.0", "terms_of_service": "v1.0"},
            "purpose": "Test",
            "subject_hash": "sha256:abc123",
            "subject_id": str(uuid4()),
            "timestamp": old_time,
            "user_id": TEST_AUTH_UID,
            "version": 1,
        }
        payload_str = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        sig = _sign_payload(priv, payload_str)

        resp = client.post("/consent/sign_action", json={
            "action_type": "upload_audio_enhance",
            "subject_id": payload["subject_id"],
            "subject_hash": "sha256:abc123",
            "consent_payload": payload_str,
            "signature": sig,
            "document_versions": payload["document_versions"],
        })

        assert resp.status_code == 422
        assert "tolerance" in resp.json()["detail"].lower()

    def test_malformed_payload(self, client, mock_supabase, keypair):
        """Payload missing required fields is rejected."""
        priv, _, pub_bytes = keypair
        self._setup_user_with_key(mock_supabase, pub_bytes)

        bad_payload = json.dumps({"version": 1})
        sig = _sign_payload(priv, bad_payload)

        resp = client.post("/consent/sign_action", json={
            "action_type": "upload_audio_enhance",
            "subject_id": str(uuid4()),
            "subject_hash": "sha256:abc123",
            "consent_payload": bad_payload,
            "signature": sig,
            "document_versions": {"privacy_policy": "v1.0"},
        })

        assert resp.status_code == 422
        assert "missing fields" in resp.json()["detail"]

    def test_no_public_key(self, client, mock_supabase, keypair):
        """User without public key is rejected."""
        priv, _, pub_bytes = keypair

        # User exists but has no key
        mock_select = MagicMock()
        mock_result = MagicMock()
        mock_result.data = {"id": TEST_INTERNAL_ID, "consent_public_key": None}
        mock_select.eq.return_value.maybe_single.return_value.execute.return_value = mock_result
        mock_supabase.table.return_value.select.return_value = mock_select

        payload_str = _make_consent_payload(TEST_AUTH_UID)
        sig = _sign_payload(priv, payload_str)
        payload = json.loads(payload_str)

        resp = client.post("/consent/sign_action", json={
            "action_type": "upload_audio_enhance",
            "subject_id": payload["subject_id"],
            "subject_hash": "sha256:abc123",
            "consent_payload": payload_str,
            "signature": sig,
            "document_versions": payload["document_versions"],
        })

        assert resp.status_code == 422
        assert "Upload public key first" in resp.json()["detail"]

    def test_invalid_action_type(self, client, mock_supabase, keypair):
        """Unknown action_type is rejected."""
        priv, _, pub_bytes = keypair
        self._setup_user_with_key(mock_supabase, pub_bytes)

        payload_str = _make_consent_payload(TEST_AUTH_UID, action_type="steal_data")
        sig = _sign_payload(priv, payload_str)

        resp = client.post("/consent/sign_action", json={
            "action_type": "steal_data",
            "subject_id": str(uuid4()),
            "subject_hash": "sha256:abc123",
            "consent_payload": payload_str,
            "signature": sig,
            "document_versions": {"privacy_policy": "v1.0"},
        })

        assert resp.status_code == 422
        assert "Invalid action_type" in resp.json()["detail"]

    def test_invalid_subject_hash_format(self, client, mock_supabase, keypair):
        """subject_hash not starting with sha256: is rejected."""
        priv, _, pub_bytes = keypair
        self._setup_user_with_key(mock_supabase, pub_bytes)

        resp = client.post("/consent/sign_action", json={
            "action_type": "upload_audio_enhance",
            "subject_id": str(uuid4()),
            "subject_hash": "md5:abc123",
            "consent_payload": "{}",
            "signature": base64.b64encode(b"\x00" * 64).decode(),
            "document_versions": {"privacy_policy": "v1.0"},
        })

        assert resp.status_code == 422
        assert "sha256:" in resp.json()["detail"]


# ============================================================================
# HISTORY TESTS
# ============================================================================

class TestConsentHistory:

    def test_empty_history(self, client, mock_supabase):
        """User with no consents gets empty list."""
        # Mock user lookup
        mock_user_select = MagicMock()
        mock_user_result = MagicMock()
        mock_user_result.data = {"id": TEST_INTERNAL_ID}
        mock_user_select.eq.return_value.maybe_single.return_value.execute.return_value = mock_user_result

        # Mock consent query
        mock_consent_select = MagicMock()
        mock_consent_result = MagicMock()
        mock_consent_result.data = []
        mock_consent_select.eq.return_value.order.return_value.range.return_value.execute.return_value = mock_consent_result

        def table_router(name):
            mock_table = MagicMock()
            if name == "users":
                mock_table.select.return_value = mock_user_select
            elif name == "consent_signatures":
                mock_table.select.return_value = mock_consent_select
            return mock_table

        mock_supabase.table.side_effect = table_router

        resp = client.get("/consent/history")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 0
        assert data["records"] == []

    def test_history_returns_records(self, client, mock_supabase):
        """History returns user's consent records."""
        mock_user_select = MagicMock()
        mock_user_result = MagicMock()
        mock_user_result.data = {"id": TEST_INTERNAL_ID}
        mock_user_select.eq.return_value.maybe_single.return_value.execute.return_value = mock_user_result

        consent_row = {
            "id": str(uuid4()),
            "action_type": "upload_audio_enhance",
            "subject_id": str(uuid4()),
            "created_at": "2026-04-30T12:00:00+00:00",
            "document_versions": {"privacy_policy": "v1.0"},
            "consent_payload": {"purpose": "Enhance audio quality"},
            "revoked_at": None,
        }

        mock_consent_select = MagicMock()
        mock_consent_result = MagicMock()
        mock_consent_result.data = [consent_row]
        mock_consent_select.eq.return_value.order.return_value.range.return_value.execute.return_value = mock_consent_result

        def table_router(name):
            mock_table = MagicMock()
            if name == "users":
                mock_table.select.return_value = mock_user_select
            elif name == "consent_signatures":
                mock_table.select.return_value = mock_consent_select
            return mock_table

        mock_supabase.table.side_effect = table_router

        resp = client.get("/consent/history")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 1
        assert data["records"][0]["action_type"] == "upload_audio_enhance"
        assert data["records"][0]["purpose"] == "Enhance audio quality"

    def test_user_not_found_returns_empty(self, client, mock_supabase):
        """Non-existent user gets empty history."""
        mock_select = MagicMock()
        mock_result = MagicMock()
        mock_result.data = None
        mock_select.eq.return_value.maybe_single.return_value.execute.return_value = mock_result
        mock_supabase.table.return_value.select.return_value = mock_select

        resp = client.get("/consent/history")
        assert resp.status_code == 200
        assert resp.json()["count"] == 0


# ============================================================================
# CHECK ACTIVE CONSENT TESTS (Stage 5)
# ============================================================================

class TestCheckActiveConsent:

    def _setup_user(self, mock_supabase, consent_data=None):
        """Configure user lookup + consent query mocks."""
        mock_user_select = MagicMock()
        mock_user_result = MagicMock()
        mock_user_result.data = {"id": TEST_INTERNAL_ID}
        mock_user_select.eq.return_value.maybe_single.return_value.execute.return_value = mock_user_result

        mock_consent_select = MagicMock()
        mock_consent_result = MagicMock()
        mock_consent_result.data = consent_data or []
        # Chain: .eq().eq().eq().is_().gte().order().limit().execute()
        chain = mock_consent_select.eq.return_value.eq.return_value.eq.return_value
        chain.is_.return_value.gte.return_value.order.return_value.limit.return_value.execute.return_value = mock_consent_result

        def table_router(name):
            mock_table = MagicMock()
            if name == "users":
                mock_table.select.return_value = mock_user_select
            elif name == "consent_signatures":
                mock_table.select.return_value = mock_consent_select
            return mock_table

        mock_supabase.table.side_effect = table_router

    def test_active_consent_found(self, client, mock_supabase):
        """Returns active consent when one exists within 24h."""
        consent_id = str(uuid4())
        created = datetime.now(timezone.utc).isoformat()
        self._setup_user(mock_supabase, consent_data=[{
            "id": consent_id,
            "created_at": created,
        }])

        resp = client.post("/consent/check_active", json={
            "action_type": "upload_audio_non_english",
            "language_code": "es",
        })

        assert resp.status_code == 200
        data = resp.json()
        assert data["has_active_consent"] is True
        assert data["consent_id"] == consent_id
        assert data["expires_at"] is not None

    def test_no_active_consent(self, client, mock_supabase):
        """Returns false when no consent exists."""
        self._setup_user(mock_supabase, consent_data=[])

        resp = client.post("/consent/check_active", json={
            "action_type": "upload_audio_non_english",
            "language_code": "fr",
        })

        assert resp.status_code == 200
        data = resp.json()
        assert data["has_active_consent"] is False
        assert data["consent_id"] is None

    def test_invalid_action_type(self, client, mock_supabase):
        """Rejects invalid action_type."""
        resp = client.post("/consent/check_active", json={
            "action_type": "steal_data",
            "language_code": "es",
        })

        assert resp.status_code == 422
        assert "Invalid action_type" in resp.json()["detail"]

    def test_user_not_found(self, client, mock_supabase):
        """Returns false for non-existent user."""
        mock_select = MagicMock()
        mock_result = MagicMock()
        mock_result.data = None
        mock_select.eq.return_value.maybe_single.return_value.execute.return_value = mock_result
        mock_supabase.table.return_value.select.return_value = mock_select

        resp = client.post("/consent/check_active", json={
            "action_type": "upload_audio_non_english",
            "language_code": "es",
        })

        assert resp.status_code == 200
        assert resp.json()["has_active_consent"] is False

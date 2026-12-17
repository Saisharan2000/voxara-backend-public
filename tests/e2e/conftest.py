"""
E2E chain test fixtures — Track 31.

Shared fixtures for all E2E chain tests. Builds on the api/ conftest pattern:
- Pre-mocks heavy deps (sentence_transformers, boto3, supabase)
- Provides authed_app / authed_client with auth + entitlement gate bypassed
- Adds a mock Supabase table router for per-table response control
"""

import base64
import os
import sys
import pytest
from uuid import UUID, uuid4
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch, AsyncMock
from pathlib import Path

# Ensure project root on path (needed before core.encryption import)
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

# Pre-mock heavy deps (same as root conftest — belt-and-suspenders)
for _mod in (
    "sentence_transformers", "sentence_transformers.models",
    "sentence_transformers.util", "huggingface_hub",
    "huggingface_hub.utils", "transformers",
    "boto3", "botocore", "botocore.exceptions",
):
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

# Fixed test user UUID — same as api/ tests for consistency.
TEST_USER_UUID = UUID("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")


def _make_allow_decision(feature_id=None):
    """Return a real EnforcementDecision that grants full access."""
    from api.entitlements.models import (
        EnforcementDecision, EnforcementMode, ReasonCode, FeatureId,
    )
    return EnforcementDecision(
        allowed=True,
        mode=EnforcementMode.FULL,
        feature=feature_id or FeatureId.VOICE_TRANSCRIPTION,
        throttle_factor=1.0,
        reason_code=ReasonCode.STATE_ACTIVE,
        ui_message="",
    )


def _make_deny_decision(feature_id=None, reason="subscription_required"):
    """Return a real EnforcementDecision that denies access."""
    from api.entitlements.models import (
        EnforcementDecision, EnforcementMode, ReasonCode, FeatureId,
    )
    return EnforcementDecision(
        allowed=False,
        mode=EnforcementMode.DENIED,
        feature=feature_id or FeatureId.VOICE_TRANSCRIPTION,
        throttle_factor=0.0,
        reason_code=ReasonCode.FEATURE_DISABLED_BY_PLAN,
        ui_message=reason,
    )


class MockTableRouter:
    """
    Fine-grained mock for Supabase table operations.

    Register per-table responses so each chain step gets realistic data:
        router.register("transcripts", "insert", [{"id": "...", ...}])
        router.register("transcripts", "select", [{"id": "...", ...}])

    Unregistered table+op combos fall back to a generic empty-data response.
    """

    def __init__(self):
        self._responses: dict[tuple[str, str], list[dict]] = {}
        self._counts: dict[tuple[str, str], int] = {}

    def register(self, table: str, op: str, data: list[dict], count: int = 0):
        self._responses[(table, op)] = data
        self._counts[(table, op)] = count

    def get(self, table: str, op: str) -> MagicMock:
        data = self._responses.get((table, op), [])
        count = self._counts.get((table, op), 0)
        result = MagicMock()
        result.data = data
        result.count = count
        return result


def _build_supabase_mock(table_router: MockTableRouter) -> MagicMock:
    """Build a Supabase client mock wired to the table router."""
    client = MagicMock()

    def _table(name):
        t = MagicMock()

        # INSERT chain
        def _insert_execute(**kw):
            return table_router.get(name, "insert")
        t.insert.return_value.execute = _insert_execute

        # SELECT chain (supports .eq().execute(), .eq().eq().execute(), .maybe_single().execute())
        eq_mock = MagicMock()

        def _select_execute(**kw):
            return table_router.get(name, "select")
        eq_mock.execute = _select_execute
        eq_mock.eq.return_value = eq_mock
        eq_mock.gte.return_value = eq_mock
        eq_mock.order.return_value = eq_mock
        eq_mock.range.return_value = eq_mock
        eq_mock.limit.return_value = eq_mock
        eq_mock.or_.return_value = eq_mock

        # maybe_single() returns a special mock whose .execute() returns
        # .data as a single dict (first item) instead of a list — matches
        # real Supabase maybe_single() behavior.
        single_mock = MagicMock()
        single_mock.eq.return_value = single_mock
        single_mock.gte.return_value = single_mock

        def _single_execute(**kw):
            result = table_router.get(name, "select")
            single_result = MagicMock()
            single_result.data = result.data[0] if result.data else None
            single_result.count = result.count
            return single_result
        single_mock.execute = _single_execute
        eq_mock.maybe_single.return_value = single_mock
        # Also handle .single() (non-maybe variant)
        eq_mock.single.return_value = single_mock

        t.select.return_value = eq_mock
        t.select.return_value.eq.return_value = eq_mock

        # UPDATE chain
        def _update_execute(**kw):
            return table_router.get(name, "update")
        update_eq = MagicMock()
        update_eq.execute = _update_execute
        update_eq.eq.return_value = update_eq
        t.update.return_value = update_eq
        t.update.return_value.eq.return_value = update_eq

        # DELETE chain
        def _delete_execute(**kw):
            return table_router.get(name, "delete")
        delete_eq = MagicMock()
        delete_eq.execute = _delete_execute
        delete_eq.eq.return_value = delete_eq
        t.delete.return_value = delete_eq
        t.delete.return_value.eq.return_value = delete_eq

        # RPC chain
        def _rpc_execute(**kw):
            return table_router.get(name, "rpc")
        t.rpc = MagicMock(return_value=MagicMock(execute=_rpc_execute))

        return t

    client.table = _table

    # auth mock (for get_supabase_admin patterns)
    client.auth.get_user.return_value = MagicMock(user=None)

    return client


@pytest.fixture
def table_router():
    """Provide a fresh MockTableRouter for per-test table response registration."""
    router = MockTableRouter()
    # Pre-register default users row with id — _resolve_internal_user_id
    # queries users.id on every authenticated endpoint
    router.register("users", "select", [{
        "id": str(TEST_USER_UUID),
        "audio_storage_bytes": 0,
        "supabase_user_id": str(TEST_USER_UUID),
    }])
    # Pre-register knowledge_nodes so Lexi takes the normal path (not Groq fallback)
    router.register("knowledge_nodes", "select", [{"id": "default-node"}], count=1)
    return router


@pytest.fixture
def authed_app(table_router):
    """
    FastAPI app with:
    - Auth bypassed (get_current_user_id → TEST_USER_UUID)
    - Entitlement gate bypassed (gate_feature → allow)
    - Supabase client mocked with table_router at every callsite
    - S3 service mocked
    - EmbeddingService mocked (returns 384-dim 0.5 vectors)
    """
    from contextlib import ExitStack
    from api.app import create_app
    from api.dependencies import get_current_user_id

    app = create_app()
    app.dependency_overrides[get_current_user_id] = lambda: TEST_USER_UUID

    sb_mock = _build_supabase_mock(table_router)

    # Patch get_supabase_client at EVERY module that imports it (not just
    # the definition site) — Python's `from X import Y` creates a local
    # reference that won't be updated by patching the source module alone.
    _sb_targets = [
        "core.database.connection.get_supabase_client",
        "api.routers.transcripts.get_supabase_client",
        "api.routers.knowledge.get_supabase_client",
        "api.routers.feedback.get_supabase_client",
        "api.routers.search.get_search_engine",
    ]
    _admin_targets = [
        "auth.client.get_supabase_admin",
        "api.routers.lexi.get_supabase_admin",
    ]

    with ExitStack() as stack:
        stack.enter_context(patch(
            "api.entitlements.feature_gate.gate_feature",
            return_value=_make_allow_decision(),
        ))
        for target in _sb_targets:
            try:
                stack.enter_context(patch(target, return_value=sb_mock))
            except (AttributeError, ModuleNotFoundError):
                pass
        for target in _admin_targets:
            try:
                stack.enter_context(patch(target, return_value=sb_mock))
            except (AttributeError, ModuleNotFoundError):
                pass
        yield app

    app.dependency_overrides.clear()


@pytest.fixture
def authed_client(authed_app):
    """TestClient wired to the auth-overridden, fully-mocked app."""
    from fastapi.testclient import TestClient
    return TestClient(authed_app)


# ---- Helpers for building realistic mock data ----

def _encrypt_for_db(plaintext: str) -> tuple[str, str, str]:
    """Encrypt text and return BYTEA hex strings (encrypted_text, iv, auth_tag)."""
    from core.encryption import encrypt_text, b64_to_bytea_hex
    key = os.urandom(32)
    ct, iv, tag = encrypt_text(plaintext, key)
    return (
        b64_to_bytea_hex(base64.b64encode(ct).decode()),
        b64_to_bytea_hex(base64.b64encode(iv).decode()),
        b64_to_bytea_hex(base64.b64encode(tag).decode()),
    )


def encrypted_transcript_payload(text: str = "Test transcript text", **extra) -> dict:
    """Build a valid encrypted transcript POST body for e2e tests."""
    from core.encryption import encrypt_text
    key = os.urandom(32)
    ct, iv, tag = encrypt_text(text, key)
    payload = {
        "encrypted_text": base64.b64encode(ct).decode(),
        "encryption_iv": base64.b64encode(iv).decode(),
        "encryption_auth_tag": base64.b64encode(tag).decode(),
        "encryption_key": base64.b64encode(key).decode(),
    }
    payload.update(extra)
    return payload


def make_transcript(
    transcript_id: str | None = None,
    raw_text: str = "Test transcript text",
    edited_text: str | None = None,
) -> dict:
    """Build a realistic transcript DB row dict with encrypted columns."""
    tid = transcript_id or str(uuid4())
    now = datetime.now(timezone.utc).isoformat()
    enc_text, enc_iv, enc_tag = _encrypt_for_db(raw_text)
    return {
        "id": tid,
        "user_id": str(TEST_USER_UUID),
        "encrypted_text": enc_text,
        "encryption_iv": enc_iv,
        "encryption_auth_tag": enc_tag,
        "encrypted_enhanced_text": None,
        "enhanced_iv": None,
        "enhanced_auth_tag": None,
        "audio_url": None,
        "audio_duration_seconds": 30,
        "audio_file_size_bytes": None,
        "language": "en",
        "enhancement_status": None,
        "enhanced_at": None,
        "is_encrypted": True,
        "embedding": None,
        "is_deleted": False,
        "created_at": now,
        "updated_at": now,
    }


def make_knowledge_node(
    node_id: str | None = None,
    title: str = "Test Node",
    content: str = "Test node content about AI and voice notes.",
    node_type: str = "note",
    source_transcript_id: str | None = None,
) -> dict:
    """Build a realistic knowledge node row dict."""
    nid = node_id or str(uuid4())
    now = datetime.now(timezone.utc).isoformat()
    return {
        "id": nid,
        "user_id": str(TEST_USER_UUID),
        "title": title,
        "content": content,
        "node_type": node_type,
        "source_transcript_id": source_transcript_id,
        "source_highlight_start": None,
        "source_highlight_end": None,
        "embedding": [0.5] * 384,
        "is_deleted": False,
        "created_at": now,
        "updated_at": now,
    }

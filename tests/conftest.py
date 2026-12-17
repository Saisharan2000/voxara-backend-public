"""Pytest configuration for backend_v2 tests."""

import sys
import uuid as _uuid_module
import numpy as _numpy_module
from pathlib import Path
from unittest.mock import MagicMock

# ============================================================================
# Phase 0 zombie tombstones — prevent collection errors from deleted modules.
# These test files import modules deleted in Phase 0.  collect_ignore stops
# pytest from attempting to import them; the skip mark inside each file is a
# belt-and-suspenders human signal only.
# ============================================================================
collect_ignore = [
    # billing_boundary Stripe-era files deleted Phase 0.3
    "billing_boundary/test_handler.py",
    "billing_boundary/test_integration.py",
    "billing_boundary/test_normalizer.py",
    "billing_boundary/test_verifier.py",
    # core.database.operations deleted Phase 0.2
    "database/test_credits.py",
    "database/test_pgvector.py",
    "database/test_rls.py",
    # api.jobs.billing_cycle deleted Phase 0.6
    "jobs/test_billing_cycle.py",
    # api.knowledge_agent deleted Phase 0.4a
    "knowledge_agent/test_conflict.py",
    "knowledge_agent/test_integration.py",
    "knowledge_agent/test_safety.py",
    # api.knowledge_index deleted Phase 0.4b
    "knowledge_index/test_index.py",
]

# Add project root to Python path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

# Pre-mock sentence_transformers / huggingface_hub / transformers before ANY
# import of api.app.  On Python 3.13 the real huggingface_hub package triggers
# a metaclass conflict (HfHubHTTPError(HTTPError, OSError)) that aborts
# collection with TypeError.  Mocking the modules here prevents the real
# import from ever running across all test suites.
for _mod in (
    "sentence_transformers",
    "sentence_transformers.models",
    "sentence_transformers.util",
    "huggingface_hub",
    "huggingface_hub.utils",
    "transformers",
):
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

# Configure sentence_transformers mock so EmbeddingService works in tests (Fix A-1).
# SentenceTransformer(model).encode(texts) must return a numpy array shaped
# (N, 384) for lists or (384,) for single strings so dimension checks pass.
_st_model_mock = MagicMock()


def _mock_encode(texts, **kwargs):
    # Deterministic: always returns 0.5-filled arrays so consistency tests pass.
    if isinstance(texts, list):
        return _numpy_module.full((len(texts), 384), 0.5, dtype=_numpy_module.float32)
    return _numpy_module.full(384, 0.5, dtype=_numpy_module.float32)


_st_model_mock.encode.side_effect = _mock_encode
sys.modules["sentence_transformers"].SentenceTransformer.return_value = _st_model_mock

# Pre-mock supabase and its HTTP stack.  Without this, different suites load
# the real package at different times, causing inconsistent auth behaviour
# depending on test ordering.
#
# Configured so that auth.get_user() returns MagicMock(user=None) by default.
# This makes get_current_user() raise HTTP 401 for any unmocked request — the
# same effect as a real Supabase rejection — so security tests that assert 401
# work correctly out-of-the-box.
#
# Tests that need an authenticated user must use app.dependency_overrides to
# supply a fake user identity directly, bypassing get_current_user entirely.
for _mod in (
    "supabase",
    "postgrest",
    "postgrest.exceptions",
    "storage3",
    "realtime",
    "gotrue",
):
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

# Make supabase.create_client() return a client whose auth.get_user() returns
# a response with user=None so that get_current_user() raises 401 by default.
_supabase_mod = sys.modules["supabase"]
_supabase_client_mock = MagicMock()
_supabase_client_mock.auth.get_user.return_value = MagicMock(user=None)
_supabase_mod.create_client.return_value = _supabase_client_mock

# ---------------------------------------------------------------------------
# Table-aware Supabase mock (Fix C-1).
#
# The mock must return data shaped for the table being queried.  Previously,
# ALL table operations returned _mock_user_data, causing ValidationErrors when
# knowledge/transcript/session endpoints tried to deserialize the response.
# ---------------------------------------------------------------------------
_mock_user_id = str(_uuid_module.uuid4())
_mock_supabase_user_id = str(_uuid_module.uuid4())

_mock_user_data = {
    'id': _mock_user_id,
    'email': 'test@example.com',
    'supabase_user_id': _mock_supabase_user_id,
    'full_name': 'Test User',
    'is_active': True,
    'plan_id': 'free',
}

_mock_knowledge_node_data = {
    'id': str(_uuid_module.uuid4()),
    'user_id': _mock_user_id,
    'title': None,
    'content': 'Mock content',
    'node_type': 'note',
    'source_transcript_id': None,
    'source_highlight_start': None,
    'source_highlight_end': None,
    'embedding': [0.5] * 384,
    'is_deleted': False,
    'is_encrypted': False,
    'encrypted_content': None,
    'encryption_iv': None,
    'encryption_auth_tag': None,
    'content_iv': None,
    'content_auth_tag': None,
    'version_number': 1,
    'created_at': '2026-01-01T00:00:00',
    'updated_at': '2026-01-01T00:00:00',
}

_mock_transcript_data = {
    'id': str(_uuid_module.uuid4()),
    'user_id': _mock_user_id,
    'session_id': str(_uuid_module.uuid4()),
    'raw_text': 'Mock transcript text',
    'edited_text': 'Mock transcript text',
    'encrypted_text': None,
    'encryption_iv': None,
    'encryption_auth_tag': None,
    'encryption_key': None,
    'is_deleted': False,
    'audio_url': None,
    'audio_duration_seconds': None,
    'language': 'en',
    'created_at': '2026-01-01T00:00:00',
    'updated_at': '2026-01-01T00:00:00',
}

_mock_session_data = {
    'id': str(_uuid_module.uuid4()),
    'user_id': _mock_user_id,
    'status': 'closed',
    'closed_at': '2026-01-01T00:00:00',
    'created_at': '2026-01-01T00:00:00',
}

_mock_connection_data = {
    'id': str(_uuid_module.uuid4()),
    'from_node_id': str(_uuid_module.uuid4()),
    'to_node_id': str(_uuid_module.uuid4()),
    'connection_type': 'related',
    'strength': 0.8,
    'reasoning': None,
    'created_by': 'user',
    'created_at': '2026-01-01T00:00:00',
    'is_deleted': False,
}

# Map table names to their default mock data
_TABLE_MOCK_DATA = {
    'users': _mock_user_data,
    'knowledge_nodes': _mock_knowledge_node_data,
    'knowledge_connections': _mock_connection_data,
    'transcripts': _mock_transcript_data,
    'sessions': _mock_session_data,
    'knowledge_node_versions': {'id': str(_uuid_module.uuid4()), 'node_id': str(_uuid_module.uuid4()), 'version_number': 1, 'content': 'v1', 'created_at': '2026-01-01T00:00:00'},
}


def _make_execute_mock(data_list, count=None):
    """Create an execute() result with .data and .count."""
    m = MagicMock()
    m.data = data_list
    m.count = count if count is not None else len(data_list)
    return m


def _make_table_mock(table_name):
    """Return a MagicMock pre-wired for the given table name.

    Insert operations echo back the input data (with auto-generated id),
    so test assertions on response content work correctly.
    """
    default_row = _TABLE_MOCK_DATA.get(table_name, _mock_user_data)
    select_exec = _make_execute_mock([default_row])
    empty_exec = _make_execute_mock([], count=0)

    mock = MagicMock()

    # --- insert: echo back input merged with defaults ---
    def _insert_side_effect(data):
        if isinstance(data, dict):
            merged = {**default_row, **data}
            if 'id' not in data:
                merged['id'] = str(_uuid_module.uuid4())
            result_data = [merged]
        else:
            result_data = [default_row]
        chain = MagicMock()
        chain.execute.return_value = _make_execute_mock(result_data)
        return chain

    mock.insert.side_effect = _insert_side_effect

    # --- select chains: return table-appropriate data ---
    # Only wire eq1 and eq2 depths.  Deeper chains (eq3+) remain as default
    # MagicMock (len=0, data is MagicMock) so endpoints that use 3+ .eq()
    # calls get "not found" by default — tests that need "found" at depth 3+
    # must patch per-test.  This preserves correct 404 behaviour for
    # get-by-id tests while allowing list/count queries to work.
    eq1 = mock.select.return_value.eq.return_value
    eq2 = eq1.eq.return_value

    for eq in (eq1, eq2):
        eq.execute.return_value = select_exec
        eq.limit.return_value.execute.return_value = select_exec
        eq.maybe_single.return_value.execute.return_value = select_exec
        eq.single.return_value.execute.return_value = select_exec
        eq.not_.return_value.execute.return_value = select_exec
        eq.order.return_value.execute.return_value = select_exec
        eq.order.return_value.range.return_value.execute.return_value = select_exec
        eq.order.return_value.limit.return_value.execute.return_value = select_exec
        eq.neq.return_value.execute.return_value = select_exec
        eq.neq.return_value.order.return_value.execute.return_value = select_exec

    # --- update chains (echo-back like insert) ---
    def _update_side_effect(data):
        if isinstance(data, dict):
            merged = {**default_row, **data}
            result_data = [merged]
        else:
            result_data = [default_row]
        chain = MagicMock()
        ue1 = chain.eq.return_value
        ue2 = ue1.eq.return_value
        for ue in (chain, ue1, ue2):
            ue.execute.return_value = _make_execute_mock(result_data)
        return chain

    mock.update.side_effect = _update_side_effect

    # --- delete chains ---
    mock.delete.return_value.eq.return_value.execute.return_value = empty_exec
    mock.delete.return_value.eq.return_value.eq.return_value.execute.return_value = empty_exec
    mock.delete.return_value.eq.return_value.eq.return_value.eq.return_value.execute.return_value = empty_exec

    # --- upsert ---
    mock.upsert.return_value.execute.return_value = select_exec

    return mock


_supabase_client_mock.table.side_effect = _make_table_mock

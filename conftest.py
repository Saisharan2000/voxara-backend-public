"""
Pytest configuration for backend_v2.

Ensures proper Python path setup for tests and provides shared fixtures.
"""

import os
import sys
from pathlib import Path
import pytest
from uuid import uuid4, UUID

# 2.9: Refuse to run test suite against production environment
_env = os.getenv("ENVIRONMENT", "").lower()
if _env == "production":
    raise RuntimeError(
        "ENVIRONMENT=production detected — refusing to run tests against production. "
        "Unset ENVIRONMENT or set it to 'staging' / 'development'."
    )
from fastapi.testclient import TestClient

# Add backend_v2 root to Python path IMMEDIATELY
backend_v2_root = Path(__file__).parent.absolute()
if str(backend_v2_root) not in sys.path:
    sys.path.insert(0, str(backend_v2_root))


def pytest_configure(config):
    """Configure pytest - runs before test collection."""
    # Ensure path is set before any imports
    backend_v2_root = Path(__file__).parent.absolute()
    if str(backend_v2_root) not in sys.path:
        sys.path.insert(0, str(backend_v2_root))


# ============================================================================
# SHARED FIXTURES FOR ALL TESTS
# ============================================================================

@pytest.fixture(scope="function")
def supabase_client():
    """
    Real Supabase client with service role for test setup/teardown.
    
    Uses service role key to bypass RLS for test data creation.
    """
    from core.database.connection import get_supabase_client
    return get_supabase_client(use_service_role=True)


@pytest.fixture(scope="function")
def test_user(supabase_client):
    """
    Create a test user in the database for integration tests.
    
    Automatically cleans up after each test.
    """
    user_data = {
        'id': str(uuid4()),
        'supabase_user_id': str(uuid4()),
        'email': f'test-{uuid4()}@example.com',
        'full_name': 'Test User',
        'is_active': True
    }
    
    # Insert test user
    result = supabase_client.table('users').insert(user_data).execute()
    user = result.data[0]
    
    yield user
    
    # Cleanup: Delete test user and all related data
    try:
        # Delete in reverse order of foreign key dependencies
        supabase_client.table('knowledge_connections').delete().eq('user_id', user['id']).execute()
        supabase_client.table('knowledge_nodes').delete().eq('user_id', user['id']).execute()
        supabase_client.table('transcripts').delete().eq('user_id', user['id']).execute()
        supabase_client.table('sessions').delete().eq('user_id', user['id']).execute()
        supabase_client.table('users').delete().eq('id', user['id']).execute()
    except Exception as e:
        # Best effort cleanup - don't fail tests if cleanup fails
        print(f"Warning: Test cleanup failed: {e}")


@pytest.fixture(scope="function")
def test_user_id(test_user):
    """
    Convenience fixture that returns just the user ID as UUID.
    
    For tests that only need the user ID, not the full user object.
    """
    return UUID(test_user['id'])


@pytest.fixture(scope="function")
def test_transcript(supabase_client, test_user):
    """
    Create a test transcript in the database for integration tests.
    
    Automatically cleans up after each test (handled by test_user cleanup cascade).
    """
    from datetime import datetime
    
    # First create a session (required by transcripts table)
    session_data = {
        'id': str(uuid4()),
        'user_id': test_user['id'],
        'status': 'closed',
        'closed_at': datetime.utcnow().isoformat()
    }
    session_result = supabase_client.table('sessions').insert(session_data).execute()
    session = session_result.data[0]
    
    # Then create transcript
    transcript_data = {
        'id': str(uuid4()),
        'user_id': test_user['id'],
        'session_id': session['id'],
        'raw_text': 'This is a test transcript from a voice note.',
        'edited_text': 'This is a test transcript from a voice note.',
        'is_deleted': False,
        'audio_url': 'https://example.com/test-audio.mp3'
    }
    
    # Insert test transcript
    result = supabase_client.table('transcripts').insert(transcript_data).execute()
    transcript = result.data[0]
    
    yield transcript
    
    # Cleanup handled by test_user cascade delete


@pytest.fixture(scope="function")
def client(test_user, supabase_client):
    """
    FastAPI test client with authentication mocked to use test_user.

    Uses app.dependency_overrides (the correct FastAPI pattern) to override
    the centralized get_current_user_id dependency. Passes the auth UUID so
    _resolve_internal_user_id() can resolve to the internal users.id.
    Also bypasses entitlement gates to avoid Supabase subscription lookups.
    """
    from api.app import create_app
    from api.dependencies import get_current_user_id
    from api.services.search_engine import reset_search_engine
    import api.services.knowledge_agent as knowledge_agent_module

    # Reset singletons to ensure fresh state
    reset_search_engine()
    knowledge_agent_module._knowledge_agent_instance = None

    app = create_app()

    # Override auth: return test user's auth UUID (supabase_user_id).
    # Endpoints call _resolve_internal_user_id(auth_uid) → users.id.
    app.dependency_overrides[get_current_user_id] = lambda: UUID(test_user['supabase_user_id'])

    # Bypass entitlement gate so tests don't need subscription data
    from unittest.mock import patch
    from api.entitlements.models import (
        EnforcementDecision, EnforcementMode, ReasonCode, FeatureId,
    )
    allow = EnforcementDecision(
        allowed=True,
        mode=EnforcementMode.FULL,
        feature=FeatureId.VOICE_TRANSCRIPTION,
        throttle_factor=1.0,
        reason_code=ReasonCode.STATE_ACTIVE,
        ui_message="",
    )

    with patch("api.entitlements.feature_gate.gate_feature", return_value=allow):
        client_instance = TestClient(app)
        yield client_instance

    app.dependency_overrides.clear()

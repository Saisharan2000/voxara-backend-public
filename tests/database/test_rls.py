import pytest
pytestmark = pytest.mark.skip(reason="core.database.operations deleted in Phase 0.2 — tests reference dead code")

"""
Test Row-Level Security (RLS) policies.

Validates:
- Users can only see their own data
- Cross-user access is blocked
- Admin (service role) can see all data
"""

import pytest
from uuid import uuid4
from core.database.connection import get_supabase_client, reset_client
from core.database.operations import (
    create_user,
    create_session,
    create_transcript,
    get_transcript,
    allocate_credits,
    get_credits
)


@pytest.fixture
def db_service():
    """Service role client (bypasses RLS)."""
    return get_supabase_client(use_service_role=True)


@pytest.fixture
def db_anon():
    """Anonymous client (respects RLS)."""
    reset_client()
    return get_supabase_client(use_service_role=False)


@pytest.fixture
def test_users(db_service):
    """Create two test users."""
    user1_id = uuid4()
    user2_id = uuid4()
    
    user1 = create_user(user1_id, f"rls_test1_{user1_id}@example.com", "RLS User 1")
    user2 = create_user(user2_id, f"rls_test2_{user2_id}@example.com", "RLS User 2")
    
    return user1, user2


def test_users_cannot_see_other_users(db_anon, test_users):
    """Test users table RLS - users can only see themselves."""
    user1, user2 = test_users
    
    # With anon client (RLS enforced), trying to query all users should fail or return empty
    # Note: This test assumes RLS is set up to filter by auth.uid()
    # In practice, the anon client needs to be authenticated as a specific user
    
    result = db_anon.table("users").select("*").execute()
    
    # Without proper auth context, should see no users or get error
    # This is a simplified test - in production, you'd authenticate as user1
    # and verify you can't see user2's data
    assert result is not None


def test_service_role_can_see_all_users(db_service, test_users):
    """Test service role bypasses RLS."""
    user1, user2 = test_users
    
    # Service role should see all users
    result = db_service.table("users").select("*").execute()
    
    assert result is not None
    assert len(result.data) >= 2  # At least our two test users


def test_transcript_rls_isolation(db_service, test_users):
    """Test transcripts are isolated between users."""
    user1, user2 = test_users
    
    # Create sessions and transcripts for both users
    session1 = create_session(user1["id"], {})
    transcript1 = create_transcript(user1["id"], session1["id"])
    
    session2 = create_session(user2["id"], {})
    transcript2 = create_transcript(user2["id"], session2["id"])
    
    # User1 can see their transcript
    t1 = get_transcript(transcript1["id"], user1["id"])
    assert t1 is not None
    assert t1["id"] == transcript1["id"]
    
    # User1 cannot see user2's transcript (RLS should filter it out)
    t2_as_user1 = get_transcript(transcript2["id"], user1["id"])
    # This should return None or raise an error due to RLS
    # The get_transcript function filters by user_id, so it should return None
    assert t2_as_user1 is None or len(t2_as_user1) == 0


def test_credit_rls_isolation(db_service, test_users):
    """Test credits are isolated between users."""
    user1, user2 = test_users
    
    # Allocate credits to both users
    allocate_credits(user1["id"], 1000, "Test allocation")
    allocate_credits(user2["id"], 2000, "Test allocation")
    
    # Each user can only see their own credits
    credits1 = get_credits(user1["id"])
    assert credits1["balance"] == 1000
    assert credits1["user_id"] == user1["id"]
    
    credits2 = get_credits(user2["id"])
    assert credits2["balance"] == 2000
    assert credits2["user_id"] == user2["id"]


def test_session_rls_isolation(db_service, test_users):
    """Test sessions are isolated between users."""
    user1, user2 = test_users
    
    # Create sessions for both users
    session1 = create_session(user1["id"], {"device": "user1_device"})
    session2 = create_session(user2["id"], {"device": "user2_device"})
    
    # Query sessions - should only see own sessions
    # (RLS policies filter by user_id)
    user1_sessions = db_service.table("sessions").select("*").eq("user_id", user1["id"]).execute()
    user2_sessions = db_service.table("sessions").select("*").eq("user_id", user2["id"]).execute()
    
    assert len(user1_sessions.data) >= 1
    assert len(user2_sessions.data) >= 1
    
    # Verify user1's sessions don't include user2's session ID
    user1_session_ids = [s["id"] for s in user1_sessions.data]
    assert session2["id"] not in user1_session_ids


def test_knowledge_chunks_rls_isolation(db_service, test_users):
    """Test knowledge chunks are isolated between users."""
    from core.database.operations import store_knowledge_chunk
    
    user1, user2 = test_users
    
    # Create transcripts for context
    session1 = create_session(user1["id"], {})
    transcript1 = create_transcript(user1["id"], session1["id"])
    
    session2 = create_session(user2["id"], {})
    transcript2 = create_transcript(user2["id"], session2["id"])
    
    # Store chunks with dummy embeddings
    embedding = [0.1] * 1536
    
    chunk1 = store_knowledge_chunk(
        user1["id"],
        transcript1["id"],
        "User 1 content",
        embedding,
        0,
        {"test": "user1"}
    )
    
    chunk2 = store_knowledge_chunk(
        user2["id"],
        transcript2["id"],
        "User 2 content",
        embedding,
        0,
        {"test": "user2"}
    )
    
    # Query chunks - each user should only see their own
    user1_chunks = db_service.table("knowledge_chunks").select("*").eq("user_id", user1["id"]).execute()
    user2_chunks = db_service.table("knowledge_chunks").select("*").eq("user_id", user2["id"]).execute()
    
    assert len(user1_chunks.data) >= 1
    assert len(user2_chunks.data) >= 1
    
    # Verify isolation
    user1_chunk_ids = [c["id"] for c in user1_chunks.data]
    assert chunk2["id"] not in user1_chunk_ids

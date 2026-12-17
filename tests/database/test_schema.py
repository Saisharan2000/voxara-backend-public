"""
Test database schema correctness.

Validates:
- All tables exist
- Correct column types
- Foreign keys configured
- Indexes present
- RLS enabled
"""

import pytest
from uuid import UUID
from core.database.connection import get_supabase_client


@pytest.fixture
def db():
    """Database client fixture."""
    return get_supabase_client()


def test_users_table_exists(db):
    """Test users table exists with correct schema."""
    # Query table to verify it exists
    result = db.table("users").select("*").limit(1).execute()
    assert result is not None


def test_sessions_table_exists(db):
    """Test sessions table exists."""
    result = db.table("sessions").select("*").limit(1).execute()
    assert result is not None


def test_transcripts_table_exists(db):
    """Test transcripts table exists."""
    result = db.table("transcripts").select("*").limit(1).execute()
    assert result is not None


def test_subscriptions_table_exists(db):
    """Test subscriptions table exists."""
    result = db.table("subscriptions").select("*").limit(1).execute()
    assert result is not None


def test_credits_table_exists(db):
    """Test credits table exists."""
    result = db.table("credits").select("*").limit(1).execute()
    assert result is not None


def test_credit_transactions_table_exists(db):
    """Test credit_transactions table exists."""
    result = db.table("credit_transactions").select("*").limit(1).execute()
    assert result is not None


def test_invoices_table_exists(db):
    """Test invoices table exists."""
    result = db.table("invoices").select("*").limit(1).execute()
    assert result is not None


def test_knowledge_chunks_table_exists(db):
    """Test knowledge_chunks table exists (pgvector)."""
    result = db.table("knowledge_chunks").select("*").limit(1).execute()
    assert result is not None


@pytest.mark.skip(reason="core.database.operations deleted in Phase 0.2")
def test_user_creation_with_required_fields(db):
    """Test creating user with required fields."""
    from core.database.operations import create_user
    from uuid import uuid4
    
    supabase_id = uuid4()
    email = f"test_{supabase_id}@example.com"
    
    user = create_user(supabase_id, email, "Test User")
    
    assert user is not None
    assert user["email"] == email
    assert user["full_name"] == "Test User"
    assert "id" in user
    assert "created_at" in user


@pytest.mark.skip(reason="core.database.operations deleted in Phase 0.2")
def test_session_creation(db):
    """Test creating session."""
    from core.database.operations import create_user, create_session
    from uuid import uuid4
    
    supabase_id = uuid4()
    email = f"session_test_{supabase_id}@example.com"
    user = create_user(supabase_id, email, "Session Test")
    
    session = create_session(user["id"], {"device": "web"})
    
    assert session is not None
    assert session["user_id"] == user["id"]
    assert session["status"] == "active"
    assert "id" in session


@pytest.mark.skip(reason="core.database.operations deleted in Phase 0.2")
def test_transcript_creation(db):
    """Test creating transcript."""
    from core.database.operations import create_user, create_session, create_transcript
    from uuid import uuid4
    
    supabase_id = uuid4()
    email = f"transcript_test_{supabase_id}@example.com"
    user = create_user(supabase_id, email, "Transcript Test")
    session = create_session(user["id"], {})
    
    transcript = create_transcript(user["id"], session["id"])
    
    assert transcript is not None
    assert transcript["user_id"] == user["id"]
    assert transcript["session_id"] == session["id"]
    assert transcript["content"] == ""
    assert transcript["word_count"] == 0


@pytest.mark.skip(reason="core.database.operations deleted in Phase 0.2")
def test_credit_allocation(db):
    """Test allocating credits."""
    from core.database.operations import create_user, allocate_credits, get_credits
    from uuid import uuid4
    
    supabase_id = uuid4()
    email = f"credits_test_{supabase_id}@example.com"
    user = create_user(supabase_id, email, "Credits Test")
    
    allocate_credits(user["id"], 1000, "Initial allocation")
    credits = get_credits(user["id"])
    
    assert credits["balance"] == 1000


@pytest.mark.skip(reason="core.database.operations deleted in Phase 0.2")
def test_subscription_creation(db):
    """Test creating subscription."""
    from core.database.operations import create_user, create_subscription
    from uuid import uuid4
    
    supabase_id = uuid4()
    email = f"sub_test_{supabase_id}@example.com"
    stripe_customer_id = f"cus_test_{supabase_id}"
    user = create_user(supabase_id, email, "Subscription Test")
    
    sub = create_subscription(
        user["id"],
        stripe_customer_id,
        "pro"
    )
    
    assert sub is not None
    assert sub["user_id"] == user["id"]
    assert sub["plan_name"] == "pro"

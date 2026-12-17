import pytest
pytestmark = pytest.mark.skip(reason="core.database.operations deleted in Phase 0.2 — tests reference dead code")

"""
Test atomic credit operations.

Validates:
- Credit allocation
- Credit consumption (atomic with optimistic locking)
- Insufficient credits error
- Credit transaction logging
- Concurrent operations
"""

import pytest
from uuid import uuid4
from core.database.operations import (
    create_user,
    allocate_credits,
    consume_credits,
    get_credits,
    check_quota,
    InsufficientCreditsError
)


@pytest.fixture
def test_user():
    """Create a test user."""
    supabase_id = uuid4()
    email = f"credit_test_{supabase_id}@example.com"
    user = create_user(supabase_id, email, "Credit Test User")
    return user


def test_allocate_credits(test_user):
    """Test allocating credits to user."""
    user_id = test_user["id"]
    
    # Allocate credits
    result = allocate_credits(user_id, 500, "Test allocation")
    
    assert result is not None
    assert result["balance"] == 500
    
    # Verify balance
    credits = get_credits(user_id)
    assert credits["balance"] == 500


def test_consume_credits_success(test_user):
    """Test consuming credits successfully."""
    user_id = test_user["id"]
    
    # Allocate initial credits
    allocate_credits(user_id, 1000, "Initial allocation")
    
    # Consume credits
    result = consume_credits(user_id, 300, "Test consumption")
    
    assert result is not None
    assert result["balance"] == 700
    
    # Verify balance
    credits = get_credits(user_id)
    assert credits["balance"] == 700


def test_consume_credits_insufficient(test_user):
    """Test consuming more credits than available."""
    user_id = test_user["id"]
    
    # Allocate limited credits
    allocate_credits(user_id, 100, "Limited allocation")
    
    # Try to consume more than available
    with pytest.raises(InsufficientCreditsError):
        consume_credits(user_id, 200, "Test overconsumption")
    
    # Verify balance unchanged
    credits = get_credits(user_id)
    assert credits["balance"] == 100


def test_check_quota(test_user):
    """Test quota checking."""
    user_id = test_user["id"]
    
    # Allocate credits
    allocate_credits(user_id, 500, "Quota test")
    
    # Check sufficient quota
    assert check_quota(user_id, 300) is True
    
    # Check insufficient quota
    assert check_quota(user_id, 600) is False


def test_credit_transaction_logging(test_user):
    """Test credit transactions are logged."""
    from core.database.connection import get_supabase_client
    
    user_id = test_user["id"]
    
    # Perform operations
    allocate_credits(user_id, 1000, "Initial")
    consume_credits(user_id, 250, "Purchase")
    allocate_credits(user_id, 500, "Bonus")
    
    # Query transactions
    db = get_supabase_client()
    result = db.table("credit_transactions").select("*").eq("user_id", user_id).order("created_at").execute()
    
    transactions = result.data
    
    # Should have 3 transactions
    assert len(transactions) >= 3
    
    # Verify transaction details
    assert transactions[0]["transaction_type"] == "allocation"
    assert transactions[0]["amount"] == 1000
    assert transactions[0]["balance_after"] == 1000
    
    assert transactions[1]["transaction_type"] == "consumption"
    assert transactions[1]["amount"] == 250
    assert transactions[1]["balance_after"] == 750
    
    assert transactions[2]["transaction_type"] == "allocation"
    assert transactions[2]["amount"] == 500
    assert transactions[2]["balance_after"] == 1250


def test_zero_credits_consumption(test_user):
    """Test consuming exactly all credits."""
    user_id = test_user["id"]
    
    # Allocate credits
    allocate_credits(user_id, 100, "Test")
    
    # Consume all
    result = consume_credits(user_id, 100, "Consume all")
    
    assert result["balance"] == 0
    
    # Verify cannot consume more
    with pytest.raises(InsufficientCreditsError):
        consume_credits(user_id, 1, "Try to overdraft")


def test_multiple_allocations(test_user):
    """Test multiple credit allocations accumulate."""
    user_id = test_user["id"]
    
    allocate_credits(user_id, 100, "First")
    allocate_credits(user_id, 200, "Second")
    allocate_credits(user_id, 300, "Third")
    
    credits = get_credits(user_id)
    assert credits["balance"] == 600


def test_credit_balance_never_negative(test_user):
    """Test credit balance cannot go negative."""
    user_id = test_user["id"]
    
    allocate_credits(user_id, 50, "Limited")
    
    # Try to consume more than available
    with pytest.raises(InsufficientCreditsError):
        consume_credits(user_id, 51, "Overdraft attempt")
    
    # Balance should remain 50
    credits = get_credits(user_id)
    assert credits["balance"] == 50


def test_concurrent_consumption_simulation(test_user):
    """Test simulated concurrent credit consumption."""
    user_id = test_user["id"]
    
    # Allocate initial credits
    allocate_credits(user_id, 1000, "Initial")
    
    # Simulate multiple consumption attempts
    # (In real concurrency, optimistic locking would prevent race conditions)
    consume_credits(user_id, 100, "Op1")
    consume_credits(user_id, 150, "Op2")
    consume_credits(user_id, 200, "Op3")
    
    # Final balance should be correct
    credits = get_credits(user_id)
    assert credits["balance"] == 550


def test_large_credit_amounts(test_user):
    """Test handling large credit amounts."""
    user_id = test_user["id"]
    
    # Allocate large amount
    allocate_credits(user_id, 1000000, "Enterprise allocation")
    
    credits = get_credits(user_id)
    assert credits["balance"] == 1000000
    
    # Consume large amount
    consume_credits(user_id, 500000, "Large consumption")
    
    credits = get_credits(user_id)
    assert credits["balance"] == 500000

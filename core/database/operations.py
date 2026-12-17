"""
Database operations module.

Implements all CRUD operations following the exact pseudocode from spec.
All operations use Supabase client and respect RLS policies.
"""

import re
from typing import Optional, Dict, List
from uuid import UUID
from datetime import datetime
from supabase import Client

from .connection import get_supabase_client


# ============================================================================
# EXCEPTIONS
# ============================================================================

class InsufficientCreditsError(Exception):
    """Raised when user doesn't have enough credits for an operation."""
    pass


class SessionNotFoundError(Exception):
    """Raised when session doesn't exist."""
    pass


class SessionClosedError(Exception):
    """Raised when trying to operate on a closed session."""
    pass


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def count_words(text: str) -> int:
    """Count words in text."""
    return len(text.split()) if text else 0


def validate_email(email: str) -> bool:
    """Validate email format using regex."""
    pattern = r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$'
    return re.match(pattern, email) is not None


# ============================================================================
# USER OPERATIONS
# ============================================================================

def create_user(supabase_user_id: UUID, email: str, full_name: str = None) -> Dict:
    """
    Create new user record after Supabase auth signup.
    
    Steps:
    1. Validate email format (regex check)
    2. Check if supabase_user_id already exists (prevent duplicates)
    3. INSERT into users table with DEFAULT values for timestamps
    4. Return created user object
    5. If duplicate key error, return existing user (idempotent)
    
    Args:
        supabase_user_id: UUID from Supabase auth
        email: User email address
        full_name: Optional full name
        
    Returns:
        User dict with all fields
        
    Raises:
        ValueError: If email format is invalid
    """
    # Step 1: Validate email
    if not validate_email(email):
        raise ValueError(f"Invalid email format: {email}")
    
    client = get_supabase_client()
    
    # Step 2: Check if user already exists (idempotent)
    existing = client.table("users").select("*").eq(
        "supabase_user_id", str(supabase_user_id)
    ).execute()
    
    if existing.data and len(existing.data) > 0:
        return existing.data[0]
    
    # Step 3: Insert new user
    user_data = {
        "supabase_user_id": str(supabase_user_id),
        "email": email,
    }
    
    if full_name:
        user_data["full_name"] = full_name
    
    # Step 4: Return created user
    result = client.table("users").insert(user_data).execute()
    return result.data[0] if result.data else None


def get_user_by_supabase_id(supabase_user_id: UUID) -> Optional[Dict]:
    """
    Retrieve user by Supabase auth ID.
    
    Steps:
    1. SELECT * FROM users WHERE supabase_user_id = $1
    2. Return User object or None if not found
    
    Args:
        supabase_user_id: UUID from Supabase auth
        
    Returns:
        User dict or None
    """
    client = get_supabase_client()
    
    result = client.table("users").select("*").eq(
        "supabase_user_id", str(supabase_user_id)
    ).execute()
    
    return result.data[0] if result.data and len(result.data) > 0 else None


def update_last_login(user_id: UUID) -> None:
    """
    Update last_login_at timestamp.
    
    Steps:
    1. UPDATE users SET last_login_at = NOW() WHERE id = $1
    2. No return value (fire and forget)
    
    Args:
        user_id: Internal user UUID
    """
    client = get_supabase_client()
    
    client.table("users").update({
        "last_login_at": datetime.now().isoformat()
    }).eq("id", str(user_id)).execute()


# ============================================================================
# SESSION OPERATIONS
# ============================================================================

def create_session(user_id: UUID, metadata: dict = None) -> Dict:
    """
    Create new dictation session.
    
    Steps:
    1. Validate user_id exists in users table
    2. INSERT into sessions with status='active', expires_at=NOW()+1hour
    3. Store metadata (device type, app version, OS version)
    4. Return Session object with generated UUID
    
    Args:
        user_id: Internal user UUID
        metadata: Optional device/session metadata
        
    Returns:
        Session dict
        
    Raises:
        ValueError: If user doesn't exist
    """
    client = get_supabase_client()
    
    # Step 1: Validate user exists
    user = client.table("users").select("id").eq("id", str(user_id)).execute()
    if not user.data or len(user.data) == 0:
        raise ValueError(f"User {user_id} does not exist")
    
    # Step 2-3: Insert session
    session_data = {
        "user_id": str(user_id),
        "status": "active",
        "metadata": metadata or {}
    }
    
    result = client.table("sessions").insert(session_data).execute()
    return result.data[0] if result.data else None


def get_active_session(user_id: UUID) -> Optional[Dict]:
    """
    Retrieve user's current active session.
    
    Steps:
    1. SELECT * FROM sessions 
       WHERE user_id = $1 AND status = 'active' 
       ORDER BY started_at DESC LIMIT 1
    2. Return Session or None
    
    Args:
        user_id: Internal user UUID
        
    Returns:
        Session dict or None
    """
    client = get_supabase_client()
    
    result = client.table("sessions").select("*").eq(
        "user_id", str(user_id)
    ).eq(
        "status", "active"
    ).order("started_at", desc=True).limit(1).execute()
    
    return result.data[0] if result.data and len(result.data) > 0 else None


def close_session(session_id: UUID) -> None:
    """
    Close session and mark closed_at timestamp.
    
    Steps:
    1. UPDATE sessions 
       SET status = 'closed', closed_at = NOW()
       WHERE id = $1 AND status = 'active'
    2. Raise error if session not found or already closed
    
    Args:
        session_id: Session UUID
        
    Raises:
        SessionNotFoundError: If session doesn't exist
        SessionClosedError: If session already closed
    """
    client = get_supabase_client()
    
    # Check session exists and is active
    session = client.table("sessions").select("*").eq("id", str(session_id)).execute()
    
    if not session.data or len(session.data) == 0:
        raise SessionNotFoundError(f"Session {session_id} not found")
    
    if session.data[0]["status"] != "active":
        raise SessionClosedError(f"Session {session_id} is already closed")
    
    # Update session
    client.table("sessions").update({
        "status": "closed",
        "closed_at": datetime.now().isoformat()
    }).eq("id", str(session_id)).execute()


def expire_old_sessions() -> int:
    """
    Background job: Mark expired sessions as 'expired'.
    
    Steps:
    1. UPDATE sessions 
       SET status = 'expired'
       WHERE status = 'active' AND expires_at < NOW()
    2. Return count of expired sessions
    
    Returns:
        Number of sessions expired
        
    Note:
        Should be called by a background job/cron
    """
    client = get_supabase_client()
    
    # Get current time
    now = datetime.now().isoformat()
    
    # Find active sessions that have expired
    expired_sessions = client.table("sessions").select("id").eq(
        "status", "active"
    ).lt("expires_at", now).execute()
    
    count = len(expired_sessions.data) if expired_sessions.data else 0
    
    if count > 0:
        # Update status to expired
        session_ids = [s["id"] for s in expired_sessions.data]
        for session_id in session_ids:
            client.table("sessions").update({
                "status": "expired"
            }).eq("id", session_id).execute()
    
    return count


# ============================================================================
# TRANSCRIPT OPERATIONS
# ============================================================================

def create_transcript(user_id: UUID, session_id: UUID) -> Dict:
    """
    Create empty transcript for new session.
    
    Steps:
    1. Validate user_id and session_id exist
    2. INSERT into transcripts with content='', word_count=0, version=1
    3. UPDATE sessions SET transcript_id = new_transcript_id WHERE id = session_id
    4. Return Transcript object
    
    Args:
        user_id: Internal user UUID
        session_id: Session UUID
        
    Returns:
        Transcript dict
        
    Raises:
        ValueError: If user or session doesn't exist
    """
    client = get_supabase_client()
    
    # Step 1: Validate user and session exist
    user = client.table("users").select("id").eq("id", str(user_id)).execute()
    if not user.data or len(user.data) == 0:
        raise ValueError(f"User {user_id} does not exist")
    
    session = client.table("sessions").select("id").eq("id", str(session_id)).execute()
    if not session.data or len(session.data) == 0:
        raise ValueError(f"Session {session_id} does not exist")
    
    # Step 2: Insert transcript
    transcript_data = {
        "user_id": str(user_id),
        "session_id": str(session_id),
        "content": "",
        "word_count": 0,
        "version": 1
    }
    
    result = client.table("transcripts").insert(transcript_data).execute()
    transcript = result.data[0] if result.data else None
    
    if not transcript:
        raise ValueError("Failed to create transcript")
    
    # Step 3: Update session with transcript_id
    client.table("sessions").update({
        "transcript_id": transcript["id"]
    }).eq("id", str(session_id)).execute()
    
    return transcript


def append_to_transcript(transcript_id: UUID, text: str) -> Dict:
    """
    Append new text to transcript (dictation mode).
    
    Steps:
    1. SELECT content, word_count, version FROM transcripts WHERE id = $1 FOR UPDATE
    2. new_content = content + ' ' + text
    3. new_word_count = count_words(new_content)
    4. UPDATE transcripts 
       SET content = new_content, 
           word_count = new_word_count,
           updated_at = NOW(),
           version = version + 1
       WHERE id = $1
    5. Return updated Transcript
    
    Args:
        transcript_id: Transcript UUID
        text: New text to append
        
    Returns:
        Updated transcript dict
        
    Note:
        Supabase doesn't support FOR UPDATE directly,
        so we rely on optimistic locking with version field
    """
    client = get_supabase_client()
    
    # Step 1: Get current transcript
    result = client.table("transcripts").select("*").eq("id", str(transcript_id)).execute()
    
    if not result.data or len(result.data) == 0:
        raise ValueError(f"Transcript {transcript_id} not found")
    
    transcript = result.data[0]
    
    # Step 2-3: Calculate new content and word count
    current_content = transcript["content"]
    new_content = (current_content + " " + text).strip() if current_content else text
    new_word_count = count_words(new_content)
    
    # Step 4: Update transcript
    updated = client.table("transcripts").update({
        "content": new_content,
        "word_count": new_word_count,
        "updated_at": datetime.now().isoformat(),
        "version": transcript["version"] + 1
    }).eq("id", str(transcript_id)).eq("version", transcript["version"]).execute()
    
    return updated.data[0] if updated.data else None


def apply_edit_operation(transcript_id: UUID, operation: Dict) -> Dict:
    """
    Apply edit (DELETE/REPLACE/INSERT) to transcript.
    
    Steps:
    1. SELECT content, edit_history, version FROM transcripts WHERE id = $1 FOR UPDATE
    2. Apply operation to content:
       - DELETE: Remove text at [start_pos:end_pos]
       - REPLACE: Replace text at [start_pos:end_pos] with new_text
       - INSERT: Insert new_text at position
    3. Append operation to edit_history JSONB array
    4. new_word_count = count_words(new_content)
    5. UPDATE transcripts 
       SET content = new_content,
           word_count = new_word_count,
           edit_history = jsonb_append(edit_history, operation),
           updated_at = NOW(),
           version = version + 1
       WHERE id = $1
    6. Return updated Transcript
    
    Args:
        transcript_id: Transcript UUID
        operation: Edit operation dict with keys:
                  - type: 'DELETE', 'REPLACE', or 'INSERT'
                  - start_pos: int (character position)
                  - end_pos: int (for DELETE/REPLACE)
                  - new_text: str (for REPLACE/INSERT)
                  
    Returns:
        Updated transcript dict
    """
    client = get_supabase_client()
    
    # Step 1: Get current transcript
    result = client.table("transcripts").select("*").eq("id", str(transcript_id)).execute()
    
    if not result.data or len(result.data) == 0:
        raise ValueError(f"Transcript {transcript_id} not found")
    
    transcript = result.data[0]
    content = transcript["content"]
    edit_history = transcript.get("edit_history", [])
    
    # Step 2: Apply operation
    op_type = operation.get("type")
    start_pos = operation.get("start_pos", 0)
    end_pos = operation.get("end_pos", 0)
    new_text = operation.get("new_text", "")
    
    if op_type == "DELETE":
        new_content = content[:start_pos] + content[end_pos:]
    elif op_type == "REPLACE":
        new_content = content[:start_pos] + new_text + content[end_pos:]
    elif op_type == "INSERT":
        new_content = content[:start_pos] + new_text + content[start_pos:]
    else:
        raise ValueError(f"Unknown operation type: {op_type}")
    
    # Step 3: Append to edit history
    if not isinstance(edit_history, list):
        edit_history = []
    edit_history.append(operation)
    
    # Step 4: Calculate new word count
    new_word_count = count_words(new_content)
    
    # Step 5: Update transcript
    updated = client.table("transcripts").update({
        "content": new_content,
        "word_count": new_word_count,
        "edit_history": edit_history,
        "updated_at": datetime.now().isoformat(),
        "version": transcript["version"] + 1
    }).eq("id", str(transcript_id)).eq("version", transcript["version"]).execute()
    
    return updated.data[0] if updated.data else None


def get_transcript(transcript_id: UUID, user_id: UUID) -> Optional[Dict]:
    """
    Retrieve transcript with RLS check.
    
    Steps:
    1. SELECT * FROM transcripts 
       WHERE id = $1 AND user_id = $2
    2. Return Transcript or None (enforces ownership)
    
    Args:
        transcript_id: Transcript UUID
        user_id: Internal user UUID
        
    Returns:
        Transcript dict or None
    """
    client = get_supabase_client()
    
    result = client.table("transcripts").select("*").eq(
        "id", str(transcript_id)
    ).eq(
        "user_id", str(user_id)
    ).execute()
    
    return result.data[0] if result.data and len(result.data) > 0 else None


# ============================================================================
# SUBSCRIPTION OPERATIONS
# ============================================================================

def create_subscription(user_id: UUID, stripe_customer_id: str, plan_name: str = 'free') -> Dict:
    """
    Create subscription after user signup.
    
    Steps:
    1. Validate user_id exists
    2. INSERT into subscriptions with status='active', plan_name=plan_name
    3. If plan is 'free', leave stripe_subscription_id NULL
    4. Return Subscription object
    5. If user already has subscription, UPDATE instead (upsert behavior)
    
    Args:
        user_id: Internal user UUID
        stripe_customer_id: Stripe customer ID
        plan_name: Subscription plan ('free', 'starter', 'pro', 'enterprise')
        
    Returns:
        Subscription dict
    """
    client = get_supabase_client()
    
    # Step 1: Validate user exists
    user = client.table("users").select("id").eq("id", str(user_id)).execute()
    if not user.data or len(user.data) == 0:
        raise ValueError(f"User {user_id} does not exist")
    
    # Check if subscription already exists (upsert)
    existing = client.table("subscriptions").select("*").eq("user_id", str(user_id)).execute()
    
    subscription_data = {
        "user_id": str(user_id),
        "stripe_customer_id": stripe_customer_id,
        "plan_name": plan_name,
        "status": "active"
    }
    
    if existing.data and len(existing.data) > 0:
        # Update existing
        result = client.table("subscriptions").update({
            "stripe_customer_id": stripe_customer_id,
            "plan_name": plan_name,
            "status": "active",
            "updated_at": datetime.now().isoformat()
        }).eq("user_id", str(user_id)).execute()
    else:
        # Insert new
        result = client.table("subscriptions").insert(subscription_data).execute()
    
    return result.data[0] if result.data else None


def sync_stripe_subscription(stripe_subscription_id: str, webhook_data: dict) -> Dict:
    """
    Sync subscription from Stripe webhook.
    
    Steps:
    1. Extract: customer_id, status, current_period_start, current_period_end, plan
    2. SELECT * FROM subscriptions WHERE stripe_subscription_id = $1
    3. If exists:
       - UPDATE status, current_period_start, current_period_end, plan_name
    4. If not exists:
       - Find user by stripe_customer_id
       - INSERT new subscription record
    5. updated_at = NOW()
    6. Return updated Subscription
    
    Args:
        stripe_subscription_id: Stripe subscription ID
        webhook_data: Webhook payload from Stripe
        
    Returns:
        Subscription dict
    """
    client = get_supabase_client()
    
    # Step 1: Extract data
    customer_id = webhook_data.get("customer")
    status = webhook_data.get("status")
    current_period_start = webhook_data.get("current_period_start")
    current_period_end = webhook_data.get("current_period_end")
    plan_name = webhook_data.get("plan", {}).get("nickname", "unknown")
    
    # Convert timestamps
    if current_period_start:
        current_period_start = datetime.fromtimestamp(current_period_start).isoformat()
    if current_period_end:
        current_period_end = datetime.fromtimestamp(current_period_end).isoformat()
    
    # Step 2: Check if subscription exists
    existing = client.table("subscriptions").select("*").eq(
        "stripe_subscription_id", stripe_subscription_id
    ).execute()
    
    if existing.data and len(existing.data) > 0:
        # Step 3: Update existing
        result = client.table("subscriptions").update({
            "status": status,
            "current_period_start": current_period_start,
            "current_period_end": current_period_end,
            "plan_name": plan_name,
            "updated_at": datetime.now().isoformat()
        }).eq("stripe_subscription_id", stripe_subscription_id).execute()
    else:
        # Step 4: Find user and insert
        user_sub = client.table("subscriptions").select("user_id").eq(
            "stripe_customer_id", customer_id
        ).execute()
        
        if not user_sub.data or len(user_sub.data) == 0:
            raise ValueError(f"No user found for Stripe customer {customer_id}")
        
        user_id = user_sub.data[0]["user_id"]
        
        result = client.table("subscriptions").insert({
            "user_id": user_id,
            "stripe_customer_id": customer_id,
            "stripe_subscription_id": stripe_subscription_id,
            "plan_name": plan_name,
            "status": status,
            "current_period_start": current_period_start,
            "current_period_end": current_period_end
        }).execute()
    
    return result.data[0] if result.data else None


def get_subscription(user_id: UUID) -> Optional[Dict]:
    """
    Get user's current subscription.
    
    Steps:
    1. SELECT * FROM subscriptions WHERE user_id = $1
    2. Return Subscription or None
    
    Args:
        user_id: Internal user UUID
        
    Returns:
        Subscription dict or None
    """
    client = get_supabase_client()
    
    result = client.table("subscriptions").select("*").eq("user_id", str(user_id)).execute()
    
    return result.data[0] if result.data and len(result.data) > 0 else None


def cancel_subscription(user_id: UUID, cancel_at_period_end: bool = True) -> Dict:
    """
    Mark subscription for cancellation.
    
    Steps:
    1. UPDATE subscriptions 
       SET cancel_at_period_end = $2,
           status = CASE WHEN $2 THEN 'active' ELSE 'canceled' END,
           updated_at = NOW()
       WHERE user_id = $1
    2. Return updated Subscription
    
    Args:
        user_id: Internal user UUID
        cancel_at_period_end: If True, keeps active until period end
        
    Returns:
        Updated subscription dict
    """
    client = get_supabase_client()
    
    # Get current subscription
    subscription = get_subscription(user_id)
    if not subscription:
        raise ValueError(f"No subscription found for user {user_id}")
    
    # Update subscription
    new_status = "active" if cancel_at_period_end else "canceled"
    
    result = client.table("subscriptions").update({
        "cancel_at_period_end": cancel_at_period_end,
        "status": new_status,
        "updated_at": datetime.now().isoformat()
    }).eq("user_id", str(user_id)).execute()
    
    return result.data[0] if result.data else None


# ============================================================================
# CREDIT OPERATIONS (ATOMIC)
# ============================================================================

def allocate_credits(user_id: UUID, amount: int, reason: str = 'subscription') -> Dict:
    """
    Add credits to user account (subscription renewal, purchase).
    
    Steps:
    1. SELECT * FROM credits WHERE user_id = $1 FOR UPDATE
    2. If not exists:
       - INSERT new credits record with balance=amount, total_allocated=amount
    3. If exists:
       - UPDATE credits 
         SET balance = balance + amount,
             total_allocated = total_allocated + amount,
             last_refill_at = NOW(),
             updated_at = NOW()
         WHERE user_id = $1
    4. Log credit transaction (see credit_transactions table)
    5. Return updated Credits object
    
    Args:
        user_id: Internal user UUID
        amount: Number of credits to add
        reason: Reason for allocation
        
    Returns:
        Credits dict
    """
    client = get_supabase_client()
    
    # Step 1: Get current credits
    existing = client.table("credits").select("*").eq("user_id", str(user_id)).execute()
    
    if not existing.data or len(existing.data) == 0:
        # Step 2: Insert new record
        credits_data = {
            "user_id": str(user_id),
            "balance": amount,
            "total_allocated": amount,
            "total_consumed": 0,
            "last_refill_at": datetime.now().isoformat()
        }
        result = client.table("credits").insert(credits_data).execute()
        credits = result.data[0] if result.data else None
        
        # Step 4: Log transaction
        log_credit_transaction(
            user_id, 'allocation', amount, 
            0, amount, reason
        )
    else:
        # Step 3: Update existing
        current_credits = existing.data[0]
        old_balance = current_credits["balance"]
        new_balance = old_balance + amount
        
        result = client.table("credits").update({
            "balance": new_balance,
            "total_allocated": current_credits["total_allocated"] + amount,
            "last_refill_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat()
        }).eq("user_id", str(user_id)).execute()
        
        credits = result.data[0] if result.data else None
        
        # Step 4: Log transaction
        log_credit_transaction(
            user_id, 'allocation', amount,
            old_balance, new_balance, reason
        )
    
    return credits


def consume_credits(user_id: UUID, amount: int, reason: str = 'stt_usage') -> Dict:
    """
    Deduct credits atomically (called on STT usage).
    
    Steps:
    1. BEGIN TRANSACTION
    2. SELECT balance FROM credits WHERE user_id = $1 FOR UPDATE
    3. If balance < amount:
       - ROLLBACK
       - Raise InsufficientCreditsError
    4. UPDATE credits 
       SET balance = balance - amount,
           total_consumed = total_consumed + amount,
           updated_at = NOW()
       WHERE user_id = $1
    5. Log credit transaction
    6. COMMIT
    7. Return updated Credits object
    
    Args:
        user_id: Internal user UUID
        amount: Number of credits to deduct
        reason: Reason for consumption
        
    Returns:
        Credits dict
        
    Raises:
        InsufficientCreditsError: If user doesn't have enough credits
    """
    client = get_supabase_client()
    
    # Note: Supabase doesn't support explicit transactions in Python client
    # We rely on atomic operations and optimistic locking
    
    # Step 2: Get current credits
    credits_result = client.table("credits").select("*").eq("user_id", str(user_id)).execute()
    
    if not credits_result.data or len(credits_result.data) == 0:
        raise InsufficientCreditsError(f"No credits record found for user {user_id}")
    
    current_credits = credits_result.data[0]
    old_balance = current_credits["balance"]
    
    # Step 3: Check sufficient balance
    if old_balance < amount:
        raise InsufficientCreditsError(
            f"Insufficient credits. Required: {amount}, Available: {old_balance}"
        )
    
    # Step 4: Update credits
    new_balance = old_balance - amount
    
    result = client.table("credits").update({
        "balance": new_balance,
        "total_consumed": current_credits["total_consumed"] + amount,
        "updated_at": datetime.now().isoformat()
    }).eq("user_id", str(user_id)).eq("balance", old_balance).execute()
    
    # Check if update succeeded (optimistic locking)
    if not result.data or len(result.data) == 0:
        # Concurrent modification detected, retry
        raise InsufficientCreditsError("Credit consumption failed due to concurrent modification")
    
    credits = result.data[0]
    
    # Step 5: Log transaction
    log_credit_transaction(
        user_id, 'consumption', amount,
        old_balance, new_balance, reason
    )
    
    return credits


def get_credits(user_id: UUID) -> Optional[Dict]:
    """
    Get user's current credit balance.
    
    Steps:
    1. SELECT * FROM credits WHERE user_id = $1
    2. Return Credits object or None
    
    Args:
        user_id: Internal user UUID
        
    Returns:
        Credits dict or None
    """
    client = get_supabase_client()
    
    result = client.table("credits").select("*").eq("user_id", str(user_id)).execute()
    
    return result.data[0] if result.data and len(result.data) > 0 else None


def check_quota(user_id: UUID, required_credits: int) -> bool:
    """
    Check if user has enough credits before operation.
    
    Steps:
    1. SELECT balance FROM credits WHERE user_id = $1
    2. Return (balance >= required_credits)
    
    Args:
        user_id: Internal user UUID
        required_credits: Number of credits needed
        
    Returns:
        True if user has enough credits, False otherwise
    """
    credits = get_credits(user_id)
    
    if not credits:
        return False
    
    return credits["balance"] >= required_credits


# ============================================================================
# CREDIT TRANSACTION LOGGING
# ============================================================================

def log_credit_transaction(
    user_id: UUID,
    transaction_type: str,
    amount: int,
    balance_before: int,
    balance_after: int,
    reason: str,
    metadata: dict = None
) -> Dict:
    """
    Create immutable audit log entry.
    
    Steps:
    1. INSERT into credit_transactions with all parameters
    2. created_at = NOW() (automatic)
    3. Return CreditTransaction object
    4. Never UPDATE or DELETE this table (audit log)
    
    Args:
        user_id: Internal user UUID
        transaction_type: 'allocation', 'consumption', or 'refund'
        amount: Credit amount (positive for allocation, negative for consumption)
        balance_before: Balance before transaction
        balance_after: Balance after transaction
        reason: Description of transaction
        metadata: Optional additional data
        
    Returns:
        Credit transaction dict
    """
    client = get_supabase_client()
    
    transaction_data = {
        "user_id": str(user_id),
        "transaction_type": transaction_type,
        "amount": amount,
        "balance_before": balance_before,
        "balance_after": balance_after,
        "reason": reason,
        "metadata": metadata or {}
    }
    
    result = client.table("credit_transactions").insert(transaction_data).execute()
    
    return result.data[0] if result.data else None


# ============================================================================
# INVOICE OPERATIONS
# ============================================================================

def sync_invoice_from_stripe(webhook_data: dict) -> Dict:
    """
    Create or update invoice from Stripe webhook.
    
    Steps:
    1. Extract: invoice_id, customer_id, amount_due, amount_paid, status, pdf_url
    2. Find user by stripe_customer_id
    3. UPSERT into invoices:
       - ON CONFLICT (stripe_invoice_id) DO UPDATE
       - SET amount_paid, status, invoice_pdf_url, updated_at
    4. Return Invoice object
    
    Args:
        webhook_data: Invoice data from Stripe webhook
        
    Returns:
        Invoice dict
    """
    client = get_supabase_client()
    
    # Step 1: Extract data
    invoice_id = webhook_data.get("id")
    customer_id = webhook_data.get("customer")
    amount_due = webhook_data.get("amount_due", 0)
    amount_paid = webhook_data.get("amount_paid", 0)
    currency = webhook_data.get("currency", "USD").upper()
    status = webhook_data.get("status")
    pdf_url = webhook_data.get("invoice_pdf")
    period_start = webhook_data.get("period_start")
    period_end = webhook_data.get("period_end")
    
    # Convert timestamps
    if period_start:
        period_start = datetime.fromtimestamp(period_start).isoformat()
    if period_end:
        period_end = datetime.fromtimestamp(period_end).isoformat()
    
    # Step 2: Find user
    subscription = client.table("subscriptions").select("user_id").eq(
        "stripe_customer_id", customer_id
    ).execute()
    
    if not subscription.data or len(subscription.data) == 0:
        raise ValueError(f"No user found for Stripe customer {customer_id}")
    
    user_id = subscription.data[0]["user_id"]
    
    # Step 3: Upsert invoice
    # Check if exists
    existing = client.table("invoices").select("*").eq(
        "stripe_invoice_id", invoice_id
    ).execute()
    
    if existing.data and len(existing.data) > 0:
        # Update existing
        result = client.table("invoices").update({
            "amount_paid": amount_paid,
            "status": status,
            "invoice_pdf_url": pdf_url,
            "updated_at": datetime.now().isoformat()
        }).eq("stripe_invoice_id", invoice_id).execute()
    else:
        # Insert new
        invoice_data = {
            "user_id": user_id,
            "stripe_invoice_id": invoice_id,
            "stripe_customer_id": customer_id,
            "amount_due": amount_due,
            "amount_paid": amount_paid,
            "currency": currency,
            "status": status,
            "invoice_pdf_url": pdf_url,
            "period_start": period_start,
            "period_end": period_end
        }
        result = client.table("invoices").insert(invoice_data).execute()
    
    return result.data[0] if result.data else None


def get_user_invoices(user_id: UUID, limit: int = 10) -> List[Dict]:
    """
    Retrieve user's invoice history.
    
    Steps:
    1. SELECT * FROM invoices 
       WHERE user_id = $1 
       ORDER BY created_at DESC 
       LIMIT $2
    2. Return list of Invoice objects
    
    Args:
        user_id: Internal user UUID
        limit: Maximum number of invoices to return
        
    Returns:
        List of invoice dicts
    """
    client = get_supabase_client()
    
    result = client.table("invoices").select("*").eq(
        "user_id", str(user_id)
    ).order("created_at", desc=True).limit(limit).execute()
    
    return result.data if result.data else []


# ============================================================================
# KNOWLEDGE OPERATIONS (pgvector)
# ============================================================================

def store_knowledge_chunk(
    user_id: UUID,
    transcript_id: UUID,
    content: str,
    embedding: List[float],
    chunk_index: int,
    metadata: dict = None
) -> Dict:
    """
    Store text chunk with vector embedding.
    
    Steps:
    1. Validate embedding dimension = 1536
    2. word_count = len(content.split())
    3. INSERT into knowledge_chunks with all parameters
    4. Return KnowledgeChunk object
    
    Args:
        user_id: Internal user UUID
        transcript_id: Source transcript UUID
        content: Text content of chunk
        embedding: Vector embedding (1536 dimensions)
        chunk_index: Position in original transcript
        metadata: Optional metadata
        
    Returns:
        Knowledge chunk dict
        
    Raises:
        ValueError: If embedding dimension is not 1536
    """
    # Step 1: Validate embedding
    if len(embedding) != 1536:
        raise ValueError(f"Embedding must be 1536 dimensions, got {len(embedding)}")
    
    client = get_supabase_client()
    
    # Step 2: Calculate word count
    word_count = count_words(content)
    
    # Step 3: Insert chunk
    chunk_data = {
        "user_id": str(user_id),
        "transcript_id": str(transcript_id),
        "content": content,
        "embedding": embedding,
        "chunk_index": chunk_index,
        "word_count": word_count,
        "metadata": metadata or {}
    }
    
    result = client.table("knowledge_chunks").insert(chunk_data).execute()
    
    return result.data[0] if result.data else None


def semantic_search(user_id: UUID, query_embedding: List[float], limit: int = 5) -> List[Dict]:
    """
    Find similar chunks using cosine similarity.
    
    Steps:
    1. SELECT *, (embedding <=> $2::vector) AS distance
       FROM knowledge_chunks
       WHERE user_id = $1
       ORDER BY embedding <=> $2::vector
       LIMIT $3
    2. Return list of KnowledgeChunk objects with similarity scores
    
    Args:
        user_id: Internal user UUID
        query_embedding: Query vector (1536 dimensions)
        limit: Maximum results to return
        
    Returns:
        List of knowledge chunk dicts with distances
        
    Note:
        Supabase Python client doesn't support pgvector operators directly yet.
        This would need to be implemented via RPC function or raw SQL.
        For now, we'll return a placeholder.
    """
    if len(query_embedding) != 1536:
        raise ValueError(f"Query embedding must be 1536 dimensions, got {len(query_embedding)}")
    
    client = get_supabase_client()
    
    # Note: Actual pgvector similarity search would need RPC function
    # This is a placeholder implementation
    
    # For now, return all chunks for user (to be filtered by vector similarity in RPC)
    result = client.table("knowledge_chunks").select("*").eq(
        "user_id", str(user_id)
    ).limit(limit).execute()
    
    return result.data if result.data else []

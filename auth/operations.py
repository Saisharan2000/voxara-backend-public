"""
Auth operations: signup, login, profile management.
"""

from typing import Tuple, Optional
from dataclasses import dataclass
from auth.client import get_supabase_client, get_supabase_admin
from auth.models import AuthUser, UserProfile
from datetime import datetime


def parse_timestamp(ts):
    """Helper to parse timestamp from Supabase response."""
    if ts is None:
        return None
    if isinstance(ts, datetime):
        return ts
    if isinstance(ts, str):
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return None


@dataclass
class SignupResult:
    """Result of signup operation."""
    user: AuthUser
    profile: UserProfile
    session_token: str


@dataclass
class LoginResult:
    """Result of login operation."""
    user: AuthUser
    session_token: str


async def signup(email: str, password: str) -> SignupResult:
    """
    Register a new user with email/password.
    
    Steps:
    1. Create auth user via Supabase Auth
    2. Create user_profile record with default credits
    3. Return authenticated session
    
    Args:
        email: User's email address
        password: User's password (min 6 chars)
    
    Returns:
        SignupResult with user, profile, and session token
    
    Raises:
        Exception: If signup fails (email exists, weak password, etc.)
    """
    # Step 1: Create auth user
    supabase = get_supabase_client()
    auth_response = supabase.auth.sign_up({
        "email": email,
        "password": password,
    })
    
    if not auth_response.user:
        raise Exception("Failed to create auth user")
    
    auth_uid = auth_response.user.id

    # Step 2a: Create users table row (required for FK constraints on transcripts, etc.)
    # NOTE: The DB trigger (migration 047) also creates this row on auth.users INSERT.
    # This explicit insert handles the /api/auth/signup path; ON CONFLICT in the
    # trigger ensures no duplication if both fire.
    admin = get_supabase_admin()
    users_data = {
        "supabase_user_id": auth_uid,
        "email": email,
        "is_active": True,
    }
    users_response = admin.table("users").insert(users_data).execute()
    if not users_response.data:
        raise Exception("Failed to create user record")

    # Resolve internal users.id - user_profiles FK references public.users(id),
    # NOT auth.users(id). See migration 047.
    internal_user_id = users_response.data[0]["id"]

    # Step 2b: Create user profile with default credits
    # 240 = Free tier monthly allowance (plan_resolver.py line 29)
    profile_data = {
        "user_id": internal_user_id,
        "plan_type": "free",
        "transcription_credits": 240,
    }

    profile_response = admin.table("user_profiles").insert(profile_data).execute()

    if not profile_response.data:
        raise Exception("Failed to create user profile")

    # Step 3: Parse results
    auth_user = AuthUser(
        user_id=auth_uid,
        email=auth_response.user.email,
        email_confirmed_at=parse_timestamp(auth_response.user.email_confirmed_at),
        created_at=parse_timestamp(auth_response.user.created_at),
    )
    
    profile = UserProfile(
        user_id=profile_response.data[0]["user_id"],
        plan_type=profile_response.data[0]["plan_type"],
        transcription_credits=profile_response.data[0]["transcription_credits"],
        created_at=parse_timestamp(profile_response.data[0]["created_at"]),
    )
    
    session_token = auth_response.session.access_token
    
    return SignupResult(
        user=auth_user,
        profile=profile,
        session_token=session_token,
    )


async def login(email: str, password: str) -> LoginResult:
    """
    Authenticate user with email/password.
    
    Args:
        email: User's email address
        password: User's password
    
    Returns:
        LoginResult with user and session token
    
    Raises:
        Exception: If login fails (invalid credentials, etc.)
    """
    supabase = get_supabase_client()
    
    auth_response = supabase.auth.sign_in_with_password({
        "email": email,
        "password": password,
    })
    
    if not auth_response.user or not auth_response.session:
        raise Exception("Invalid email or password")
    
    user = AuthUser(
        user_id=auth_response.user.id,
        email=auth_response.user.email,
        email_confirmed_at=parse_timestamp(auth_response.user.email_confirmed_at),
        created_at=parse_timestamp(auth_response.user.created_at),
    )
    
    return LoginResult(
        user=user,
        session_token=auth_response.session.access_token,
    )


async def logout(session_token: str) -> None:
    """
    Sign out user and invalidate session.
    
    Args:
        session_token: The access token to invalidate
    """
    supabase = get_supabase_client()
    supabase.auth.sign_out()


async def deduct_credits(user_id: str, amount: int = 1) -> int:
    """
    Deduct transcription credits from user's account.
    
    Args:
        user_id: User's UUID
        amount: Number of credits to deduct (default: 1)
    
    Returns:
        Remaining credits after deduction
    
    Raises:
        Exception: If user has insufficient credits or update fails
    """
    # TODO: Use regular client once RLS policies are set up
    # For now, use admin client to bypass RLS during testing
    supabase = get_supabase_admin()
    
    # Fetch current credits
    response = supabase.table("user_profiles").select("transcription_credits").eq("user_id", user_id).single().execute()
    
    if not response.data:
        raise Exception("User profile not found")
    
    current_credits = response.data["transcription_credits"]
    
    if current_credits < amount:
        raise Exception(f"Insufficient credits. Have {current_credits}, need {amount}")
    
    # Deduct credits
    new_credits = current_credits - amount
    update_response = supabase.table("user_profiles").update({
        "transcription_credits": new_credits
    }).eq("user_id", user_id).execute()
    
    if not update_response.data:
        raise Exception("Failed to update credits")
    
    return new_credits

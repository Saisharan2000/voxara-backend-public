"""
FastAPI middleware and dependencies for authentication.
"""

from typing import Optional
from fastapi import Depends, Header, HTTPException, status
from auth.client import get_supabase_client, get_supabase_admin
from auth.models import AuthUser, UserProfile
from datetime import datetime


async def get_current_user(
    authorization: Optional[str] = Header(None)
) -> AuthUser:
    """
    FastAPI dependency to extract and verify the current user from JWT.
    
    Usage:
        @app.get("/api/profile")
        async def get_profile(user: AuthUser = Depends(get_current_user)):
            return {"user_id": user.user_id}
    
    Raises:
        HTTPException: 401 if token is missing or invalid
    """
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Extract token from "Bearer <token>"
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authorization header format. Use: Bearer <token>",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    token = parts[1]
    
    # Verify token with Supabase
    try:
        supabase = get_supabase_client()
        response = supabase.auth.get_user(token)
        
        if not response or not response.user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        
        user = response.user
        
        # Fetch role from users table using supabase_user_id
        # Use admin client to bypass RLS for authorization checks
        admin_client = get_supabase_admin()
        user_record = admin_client.table("users").select("role").eq("supabase_user_id", user.id).maybe_single().execute()
        
        if not user_record or not user_record.data:
            # User authenticated but not in public.users table
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User account not found. Please complete registration.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        
        user_role = user_record.data.get("role", "user")
        
        # Parse timestamps - handle both string and datetime objects
        def parse_timestamp(ts):
            if ts is None:
                return None
            if isinstance(ts, datetime):
                return ts
            if isinstance(ts, str):
                return datetime.fromisoformat(ts.replace("Z", "+00:00"))
            return None
        
        return AuthUser(
            user_id=user.id,
            email=user.email,
            email_confirmed_at=parse_timestamp(user.email_confirmed_at),
            created_at=parse_timestamp(user.created_at),
            role=user_role,
        )
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Authentication failed: {str(e)}",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def get_user_profile(user: AuthUser = Depends(get_current_user)) -> UserProfile:
    """
    Fetch user profile from database.
    
    Usage:
        @app.get("/api/credits")
        async def get_credits(
            user: AuthUser = Depends(get_current_user),
            profile: UserProfile = Depends(get_user_profile)
        ):
            return {"credits": profile.transcription_credits}
    
    Raises:
        HTTPException: 404 if profile not found
    """
    # TODO: Use regular client once RLS policies are set up
    # For now, use admin client to bypass RLS during testing
    from auth.client import get_supabase_admin
    supabase = get_supabase_admin()
    
    try:
        response = supabase.table("user_profiles").select("*").eq("user_id", user.user_id).single().execute()
        
        if not response.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User profile not found",
            )
        
        data = response.data
        
        # Parse timestamp - handle both string and datetime objects
        def parse_timestamp(ts):
            if ts is None:
                return None
            if isinstance(ts, datetime):
                return ts
            if isinstance(ts, str):
                return datetime.fromisoformat(ts.replace("Z", "+00:00"))
            return None
        
        return UserProfile(
            user_id=data["user_id"],
            plan_type=data["plan_type"],
            transcription_credits=data["transcription_credits"],
            created_at=parse_timestamp(data["created_at"]),
        )
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch user profile: {str(e)}",
        )


def require_auth(user: AuthUser) -> AuthUser:
    """
    Simple dependency that just requires authentication.
    Useful for endpoints that need auth but don't need the full profile.
    
    Usage:
        @app.post("/api/start-session")
        async def start_session(user: AuthUser = Depends(require_auth)):
            return create_session(user.user_id)
    """
    return user

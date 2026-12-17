"""
Authentication middleware.

Verifies JWT tokens and extracts user identity from Supabase Auth.
"""

from typing import Optional, Dict
from fastapi import HTTPException, Header, status
from supabase import Client

from infra.supabase.client import get_supabase_client
from auth.client import get_supabase_admin


class AuthenticationError(Exception):
    """Raised when authentication fails."""
    pass


class AuthorizationError(Exception):
    """Raised when user lacks required permissions."""
    pass


async def get_current_user(
    authorization: Optional[str] = Header(None)
) -> Dict[str, str]:
    """
    Extract and verify current user from JWT token.
    
    This dependency is used in FastAPI routes to enforce authentication:
    
    Example:
        @router.post("/dictation")
        async def dictate(
            current_user: dict = Depends(get_current_user)
        ):
            user_id = current_user["user_id"]
            ...
    
    Args:
        authorization: Authorization header (Bearer token)
        
    Returns:
        Dict containing user_id and email
        
    Raises:
        HTTPException: 401 if token invalid or missing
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
            detail="Invalid authorization header format. Expected: Bearer <token>",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    token = parts[1]
    
    # Verify token with Supabase
    try:
        print(f"[AUTH] Verifying token: {token[:20]}...")
        supabase = get_supabase_admin()
        print(f"[AUTH] Supabase client: {supabase}")
        user = supabase.auth.get_user(token)
        print(f"[AUTH] Supabase response: {user}")
        
        if not user or not user.user:
            print(f"[AUTH] Invalid user object: user={user}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        
        print(f"[AUTH] User verified: {user.user.id}")
        return {
            "user_id": user.user.id,
            "email": user.user.email or "",
        }
        
    except HTTPException:
        # Re-raise HTTP exceptions as-is
        raise
    except Exception as e:
        # Log error for debugging
        print(f"[AUTH] Token verification exception: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token verification failed",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def get_optional_user(
    authorization: Optional[str] = Header(None)
) -> Optional[Dict[str, str]]:
    """
    Extract user if token provided, otherwise return None.
    
    Use this for endpoints that support both authenticated and anonymous access.
    
    Args:
        authorization: Authorization header (Bearer token)
        
    Returns:
        Dict with user_id and email, or None if no token
    """
    if not authorization:
        return None
    
    try:
        return await get_current_user(authorization)
    except HTTPException:
        return None


def verify_user_owns_session(session_id: str, user_id: str) -> bool:
    """
    Verify that a session belongs to a specific user.
    
    Args:
        session_id: Session to check
        user_id: User claiming ownership
        
    Returns:
        True if user owns session
        
    Raises:
        HTTPException: 403 if session doesn't belong to user
        HTTPException: 404 if session not found
    """
    try:
        supabase = get_supabase_client()
        
        # Query session with RLS enforced
        result = supabase.table("sessions").select("user_id").eq("id", session_id).execute()
        
        if not result.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Session {session_id} not found"
            )
        
        session_user_id = result.data[0]["user_id"]
        
        if session_user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You don't have permission to access this session"
            )
        
        return True
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Session verification error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to verify session ownership"
        )

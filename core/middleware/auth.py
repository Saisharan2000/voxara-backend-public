"""
Authentication Middleware

Authorization decorators and middleware for API endpoints.
Includes founder/admin role checking for analytics dashboard.

Part of Track 10 Phase 10.2.
"""

from fastapi import Depends, HTTPException, status
from auth.models import AuthUser
from auth.middleware import get_current_user


async def require_founder(
    current_user: AuthUser = Depends(get_current_user)
) -> AuthUser:
    """
    Require user to have 'founder' or 'admin' role.
    
    Used by analytics endpoints to restrict access to authorized users only.
    
    Args:
        current_user: Current authenticated user from JWT
        
    Returns:
        User object if authorized
        
    Raises:
        HTTPException 403: If user does not have founder/admin role
        
    Example:
        @router.get("/analytics/summary")
        async def get_summary(user = Depends(require_founder)):
            # Only founders/admins can access this endpoint
            pass
    """
    if current_user.role not in ['founder', 'admin']:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. This endpoint requires founder or admin role.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    return current_user


async def require_admin(
    current_user: AuthUser = Depends(get_current_user)
) -> AuthUser:
    """
    Require user to have 'admin' role (stricter than founder).
    
    For endpoints that should only be accessible to system administrators.
    
    Args:
        current_user: Current authenticated user from JWT
        
    Returns:
        User object if authorized
        
    Raises:
        HTTPException 403: If user does not have admin role
    """
    if current_user.role != 'admin':
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. This endpoint requires admin role.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    return current_user

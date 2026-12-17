"""
WebSocket authentication guard.

Validates JWT tokens and extracts user_id.
Boundary layer - does NOT touch frozen slices.
"""

import logging
from typing import Optional
from fastapi import WebSocketException, status
from auth.client import get_supabase_admin

logger = logging.getLogger(__name__)


class WebSocketAuthError(Exception):
    """Raised when WebSocket authentication fails."""
    pass


async def authenticate_websocket(token: str) -> str:
    """
    Authenticate WebSocket connection via Supabase JWT.
    
    Args:
        token: JWT token from query parameter
        
    Returns:
        user_id: UUID of authenticated user (from auth.users)
        
    Raises:
        WebSocketAuthError: If token is invalid or expired
        
    Design:
        - Extract and verify JWT
        - Return user_id only
        - No session creation here
        - No persistence here
    """
    # DEBUG: log token prefix/length — remove after 4003 investigation is resolved
    logger.info(f"[WS_AUTH] token prefix: {token[:20] if token else 'NONE'}")
    logger.info(f"[WS_AUTH] token length: {len(token) if token else 0}")

    if not token:
        raise WebSocketAuthError("Missing authentication token")

    try:
        # Verify JWT with Supabase
        supabase = get_supabase_admin()
        user_response = supabase.auth.get_user(token)
        
        if not user_response or not user_response.user:
            raise WebSocketAuthError("Invalid token: user not found")
        
        user_id = user_response.user.id
        
        if not user_id:
            raise WebSocketAuthError("Invalid token: missing user_id")
        
        return user_id
        
    except Exception as e:
        # Log but don't expose internal details
        raise WebSocketAuthError(f"Authentication failed: {str(e)}")


def reject_websocket(reason: str) -> WebSocketException:
    """
    Create a WebSocket rejection exception.
    
    Args:
        reason: Human-readable rejection reason
        
    Returns:
        WebSocketException with 403 Forbidden status
    """
    return WebSocketException(
        code=status.WS_1008_POLICY_VIOLATION,
        reason=reason
    )

"""
ToS Compliance Middleware

Middleware to enforce Terms of Service acceptance and re-consent requirements.
Part of Track 8 Phase 8.2 - Legal Consent System.
"""

from typing import Callable, Optional
from fastapi import Request, HTTPException, status
from fastapi.responses import JSONResponse
import logging

from core.config.legal_config import (
    CURRENT_TOS_VERSION,
    TOS_EXEMPT_ENDPOINTS,
    requires_reconsent,
    get_tos_url
)

logger = logging.getLogger(__name__)


class ToSComplianceMiddleware:
    """
    Middleware to enforce ToS compliance.
    
    - Checks if user has accepted current ToS version
    - Blocks access to protected endpoints if ToS is outdated
    - Allows exempt endpoints (public, auth, ToS acceptance)
    """
    
    def __init__(self, app):
        """
        Initialize middleware.
        
        Args:
            app: FastAPI application instance
        """
        self.app = app
    
    async def __call__(self, scope, receive, send):
        """
        ASGI middleware call.
        
        Args:
            scope: ASGI scope
            receive: ASGI receive channel
            send: ASGI send channel
        """
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        
        request = Request(scope, receive)
        
        # Check if endpoint is exempt from ToS check
        if self._is_exempt_endpoint(request.url.path):
            await self.app(scope, receive, send)
            return
        
        # Check if user is authenticated
        # NOTE: This assumes authentication middleware runs BEFORE this middleware
        user = getattr(request.state, 'user', None)
        
        if not user:
            # Not authenticated - let authentication middleware handle it
            await self.app(scope, receive, send)
            return
        
        # Check ToS compliance
        user_version = getattr(user, 'legal_consent_version', None)
        
        if not user_version:
            # User has never accepted ToS
            response = JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={
                    "error": "tos_not_accepted",
                    "message": "Terms of Service not accepted",
                    "current_version": CURRENT_TOS_VERSION,
                    "action_required": "accept_tos",
                    "tos_url": get_tos_url()
                }
            )
            await response(scope, receive, send)
            return
        
        # Check if re-consent is required
        if requires_reconsent(user_version, CURRENT_TOS_VERSION):
            response = JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={
                    "error": "tos_outdated",
                    "message": "Terms of Service updated - re-acceptance required",
                    "user_version": user_version,
                    "current_version": CURRENT_TOS_VERSION,
                    "action_required": "accept_tos",
                    "tos_url": get_tos_url()
                }
            )
            await response(scope, receive, send)
            return
        
        # ToS compliance OK - proceed with request
        await self.app(scope, receive, send)
    
    def _is_exempt_endpoint(self, path: str) -> bool:
        """
        Check if endpoint is exempt from ToS check.
        
        Args:
            path: Request path
        
        Returns:
            True if exempt, False otherwise
        """
        # Exact match
        if path in TOS_EXEMPT_ENDPOINTS:
            return True
        
        # Prefix match (for wildcard exempt endpoints)
        for exempt_path in TOS_EXEMPT_ENDPOINTS:
            if path.startswith(exempt_path):
                return True
        
        return False


async def check_tos_compliance(request: Request, user = None) -> bool:
    """
    Dependency function to check ToS compliance.
    
    Can be used as a FastAPI dependency for specific endpoints.
    
    Args:
        request: FastAPI request
        user: Current user (injected by auth dependency)
    
    Returns:
        True if compliant
    
    Raises:
        HTTPException: 403 if ToS not accepted or outdated
    """
    if not user:
        # No user - not authenticated (let auth handle it)
        return True
    
    user_version = getattr(user, 'legal_consent_version', None)
    
    if not user_version:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "tos_not_accepted",
                "message": "Terms of Service not accepted",
                "current_version": CURRENT_TOS_VERSION,
                "action_required": "accept_tos",
                "tos_url": get_tos_url()
            }
        )
    
    if requires_reconsent(user_version, CURRENT_TOS_VERSION):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "tos_outdated",
                "message": "Terms of Service updated - re-acceptance required",
                "user_version": user_version,
                "current_version": CURRENT_TOS_VERSION,
                "action_required": "accept_tos",
                "tos_url": get_tos_url()
            }
        )
    
    return True

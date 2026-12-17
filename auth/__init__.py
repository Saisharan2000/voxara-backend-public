"""
Authentication module for Voice Notes AI.

Provides Supabase-based authentication and user management.
"""

from auth.client import get_supabase_client, get_supabase_admin
from auth.middleware import get_current_user, require_auth
from auth.models import AuthUser, UserProfile

__all__ = [
    "get_supabase_client",
    "get_supabase_admin",
    "get_current_user",
    "require_auth",
    "AuthUser",
    "UserProfile",
]

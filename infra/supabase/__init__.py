"""
Supabase infrastructure.

Provides authenticated Supabase client for the application.
"""

from infra.supabase.client import get_supabase_client, init_supabase

__all__ = ["get_supabase_client", "init_supabase"]

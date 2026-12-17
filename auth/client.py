"""
Supabase client initialization and configuration.
"""

import os
import threading
from typing import Optional
import httpx
from supabase import create_client, Client, ClientOptions
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

_client: Optional[Client] = None
_admin_client: Optional[Client] = None
_lock = threading.Lock()


def _make_http1_client() -> httpx.Client:
    """Create an httpx client with HTTP/2 disabled to avoid RemoteProtocolError
    from stale HTTP/2 connections in long-running Docker containers."""
    return httpx.Client(http2=False)


def get_supabase_client() -> Client:
    """
    Get the Supabase client for user-level operations.
    Uses the anon key - respects RLS policies.
    """
    global _client
    if _client is None:
        with _lock:
            if _client is None:
                url = os.getenv("SUPABASE_URL")
                key = os.getenv("SUPABASE_ANON_KEY")
                if not url or not key:
                    raise ValueError(
                        "Missing Supabase credentials. "
                        "Set SUPABASE_URL and SUPABASE_ANON_KEY in .env file"
                    )
                opts = ClientOptions(httpx_client=_make_http1_client())
                _client = create_client(url, key, opts)
    return _client


def get_supabase_admin() -> Client:
    """
    Get the Supabase admin client for service-level operations.
    Uses the service_role key - bypasses RLS policies.

    WARNING: Use only for admin operations, background jobs, and signup flows.
    """
    global _admin_client
    if _admin_client is None:
        with _lock:
            if _admin_client is None:
                url = os.getenv("SUPABASE_URL")
                key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
                if not url or not key:
                    raise ValueError(
                        "Missing Supabase admin credentials. "
                        "Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in .env file"
                    )
                opts = ClientOptions(httpx_client=_make_http1_client())
                _admin_client = create_client(url, key, opts)
    return _admin_client

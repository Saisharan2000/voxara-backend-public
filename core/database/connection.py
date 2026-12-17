"""
Database connection module — single source of truth for Supabase clients.

Two named accessors:
  get_service_client() — service role key, bypasses RLS (admin/background ops)
  get_anon_client()    — anon key, respects RLS (user-facing ops)

Both singletons are initialised lazily and protected by a threading.Lock
so concurrent startup requests (e.g. FastAPI lifespan on a multi-threaded worker)
cannot race to create duplicate clients.

Backward-compat alias:
  get_supabase_client(use_service_role=True) delegates to the named accessors.
"""

import os
import threading
from typing import Optional

from supabase import create_client, Client
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

_service_client: Optional[Client] = None
_anon_client: Optional[Client] = None
_lock = threading.Lock()


def get_service_client() -> Client:
    """
    Get the service-role Supabase client (bypasses RLS).

    Thread-safe double-checked locking — safe to call from multiple async workers.
    """
    global _service_client
    if _service_client is None:
        with _lock:
            if _service_client is None:
                url = os.getenv("SUPABASE_URL")
                key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY")
                if not url:
                    raise ValueError("SUPABASE_URL environment variable not set")
                if not key:
                    raise ValueError("SUPABASE_SERVICE_ROLE_KEY environment variable not set")
                _service_client = create_client(url, key)
    return _service_client


def get_anon_client() -> Client:
    """
    Get the anon-key Supabase client (respects RLS).

    Thread-safe double-checked locking.
    """
    global _anon_client
    if _anon_client is None:
        with _lock:
            if _anon_client is None:
                url = os.getenv("SUPABASE_URL")
                key = os.getenv("SUPABASE_ANON_KEY")
                if not url:
                    raise ValueError("SUPABASE_URL environment variable not set")
                if not key:
                    raise ValueError("SUPABASE_ANON_KEY environment variable not set")
                _anon_client = create_client(url, key)
    return _anon_client


def get_supabase_client(use_service_role: bool = True) -> Client:
    """
    Backward-compatible accessor — delegates to named accessors.

    Prefer get_service_client() / get_anon_client() in new code.
    """
    return get_service_client() if use_service_role else get_anon_client()


def reset_client() -> None:
    """
    Reset all singletons (useful for testing).
    """
    global _service_client, _anon_client
    with _lock:
        _service_client = None
        _anon_client = None

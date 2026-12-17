"""
Supabase client — compatibility shim.

All production code should import from core.database.connection directly.
This module is kept for backward compatibility with existing test/script imports.
"""

from core.database.connection import get_service_client as get_supabase_client  # noqa: F401


def init_supabase():
    """
    No-op: client is now lazily initialised on first use.
    Kept for backward compatibility with app.py startup event.
    """
    pass

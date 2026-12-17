"""
Conftest for webhook tests - Milestone 1.
"""
import sys
from unittest.mock import MagicMock

# Mock supabase before any imports.
# Use guard so the root conftest's configured mock (user=None) is not clobbered.
for _mod in (
    "supabase",
    "postgrest",
    "postgrest.exceptions",
    "storage3",
    "realtime",
    "gotrue",
    "httpx",
):
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

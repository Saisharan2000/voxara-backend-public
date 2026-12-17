"""
Conftest for billing tests - Milestone 1.
"""
import sys
from unittest.mock import MagicMock

# Mock heavyweight / incompatible packages before any imports.
# sentence_transformers → huggingface_hub has a metaclass conflict on Python 3.13
# that causes TypeError at import time. Pre-mocking prevents api.app from
# reaching the real package during test collection.
for _mod in (
    "sentence_transformers",
    "sentence_transformers.models",
    "sentence_transformers.util",
    "huggingface_hub",
    "huggingface_hub.utils",
    "transformers",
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

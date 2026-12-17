"""
Context-layer encryption-at-rest helper (Context Layer v0.1 — Slice S1).

The context layer (follow-up engine) derives a small amount of content-bearing
text itself (thread labels, the follow-up gap, non-note Lexi turns). That content
must NEVER be stored in plaintext at rest (design: PART A — the privacy GATE).

This module is the thin, single crypto seam for that content. It wraps Fernet
(`cryptography`, already pinned in requirements.txt) keyed by an env secret.

Honesty bar (state plainly, never over-claim):
  - This is SERVER-READABLE encryption-at-rest: the app server holds the key in
    its env (`CONTEXT_LAYER_ENC_KEY`), never in the DB. It is the same strength as
    other server-generated data and is WEAKER than the client-key notes in
    knowledge_nodes (where the server never holds a usable key).
  - It protects against an at-rest DB exposure (a stolen Supabase dump WITHOUT the
    app server's env) — NOT against a fully-compromised app server. This is
    consistent with "private at rest, NOT E2E in use". Never describe it as
    zero-knowledge.

Fail-closed (ties to the OFF gate):
  - If `CONTEXT_LAYER_ENC_KEY` is missing or invalid, the FIRST encrypt/decrypt/
    hash call RAISES. We never silently fall back to storing plaintext. The engine
    cannot run its content paths without the key.

Why Fernet (not the bare AES-GCM in core/encryption.py):
  - Fernet is a self-contained authenticated token (it bundles version + timestamp
    + IV + ciphertext + HMAC into ONE urlsafe-base64 string). That maps cleanly to
    a single `*_enc TEXT` column per field — no separate iv/tag columns to carry —
    which is exactly the v0.1 storage shape. core/encryption.py's AES-GCM is the
    CLIENT-key note path (separate iv/tag transport, user-held key); this is a
    distinct, server-held key for server-derived context content.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger(__name__)

# Env var holding the 44-char urlsafe-base64 Fernet key (base64 of 32 bytes).
# Never committed, never stored in the DB, never logged.
ENV_KEY_NAME = "CONTEXT_LAYER_ENC_KEY"

# Domain separation for the entity HMAC so the keyed hash can never be confused
# with any other use of the same secret.
_ENTITY_HASH_INFO = b"context-layer-entity-hash:v1"

# Cached singletons (built once, on first use — fail-closed at that point).
_fernet: Optional[Fernet] = None
_hmac_key: Optional[bytes] = None


class ContextCryptoNotConfigured(RuntimeError):
    """Raised when CONTEXT_LAYER_ENC_KEY is missing or invalid (fail-closed)."""


def _raw_key() -> bytes:
    """Return the raw env key bytes (the urlsafe-base64 Fernet key, ascii).

    Raises ContextCryptoNotConfigured if unset/empty — fail-closed.
    """
    raw = os.environ.get(ENV_KEY_NAME)
    if not raw or not raw.strip():
        raise ContextCryptoNotConfigured(
            f"{ENV_KEY_NAME} is not set. The context layer refuses to store content "
            "without an encryption key (fail-closed). Set it (base64 of 32 random "
            "bytes, e.g. Fernet.generate_key()) in the backend env."
        )
    return raw.strip().encode("ascii")


def _get_fernet() -> Fernet:
    """Build + cache the Fernet instance. Fail-closed on a missing/invalid key."""
    global _fernet
    if _fernet is None:
        try:
            _fernet = Fernet(_raw_key())
        except ContextCryptoNotConfigured:
            raise
        except Exception as exc:  # malformed key (wrong length / not base64)
            raise ContextCryptoNotConfigured(
                f"{ENV_KEY_NAME} is invalid (must be a 44-char urlsafe-base64 "
                "Fernet key = base64 of 32 bytes)."
            ) from exc
    return _fernet


def _get_hmac_key() -> bytes:
    """Derive + cache the HMAC key for entity_hash from the Fernet key.

    Derivation: HMAC-SHA256(fernet_key_bytes, info) so the hashing key is
    cryptographically separated from the encryption key while staying deterministic
    per deploy (a per-deploy keyed hash → not a global rainbow-table target).
    """
    global _hmac_key
    if _hmac_key is None:
        # Decode the urlsafe-base64 Fernet key to its 32 raw bytes, then derive.
        try:
            key_material = base64.urlsafe_b64decode(_raw_key())
        except Exception as exc:
            raise ContextCryptoNotConfigured(
                f"{ENV_KEY_NAME} is invalid (not decodable urlsafe-base64)."
            ) from exc
        _hmac_key = hmac.new(key_material, _ENTITY_HASH_INFO, hashlib.sha256).digest()
    return _hmac_key


def reset_cache() -> None:
    """Clear the cached key/Fernet (TEST ONLY — e.g. after monkeypatching env)."""
    global _fernet, _hmac_key
    _fernet = None
    _hmac_key = None


def encrypt(plaintext: Optional[str]) -> Optional[str]:
    """Encrypt a content string → a Fernet token (urlsafe-base64 TEXT).

    None passes through (None → None) so callers can blindly encrypt optional
    fields. Empty string is treated as content and encrypted (round-trips back to
    "") — only None is the "absent" sentinel. Fail-closed: raises if the key is
    missing/invalid (never returns plaintext).
    """
    if plaintext is None:
        return None
    token = _get_fernet().encrypt(plaintext.encode("utf-8"))
    return token.decode("ascii")


def decrypt(ciphertext: Optional[str]) -> Optional[str]:
    """Decrypt a Fernet token back to the original string.

    None passes through (None → None). Fail-closed on a missing/invalid key.
    Raises InvalidToken if the token is corrupt or was made with a different key
    (we do NOT swallow this — a silent None would hide data loss/key drift).
    """
    if ciphertext is None:
        return None
    plaintext_bytes = _get_fernet().decrypt(ciphertext.encode("ascii"))
    return plaintext_bytes.decode("utf-8")


def entity_hash(value: Optional[str]) -> Optional[str]:
    """Keyed HMAC-SHA256 hex digest of a normalized entity, for EXACT-match lookup.

    Lets the engine do a fast, indexed exact-match on the entity WITHOUT storing
    the plaintext entity. Deterministic (same input + same key → same digest) so it
    is queryable; keyed (HMAC, per-deploy key) so it is not a global rainbow target.

    Normalization: strip + casefold (so "Fever" and "fever " collide as the same
    entity). None / empty (after strip) → None (no entity → no hash to match on).
    """
    if value is None:
        return None
    normalized = value.strip().casefold()
    if not normalized:
        return None
    return hmac.new(
        _get_hmac_key(), normalized.encode("utf-8"), hashlib.sha256
    ).hexdigest()


# Re-export for callers that want to catch the configuration error explicitly.
__all__ = [
    "encrypt",
    "decrypt",
    "entity_hash",
    "reset_cache",
    "ContextCryptoNotConfigured",
    "ENV_KEY_NAME",
    "InvalidToken",
]

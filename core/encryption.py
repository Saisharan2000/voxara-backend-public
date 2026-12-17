"""
AES-256-GCM encryption utilities for transcript-at-rest encryption.

All encryption/decryption uses user-held keys that are NEVER persisted
on the backend. Keys exist in memory only during request processing
and are zeroed immediately after use.

Security invariants:
  - Key is exactly 32 bytes (256 bits)
  - IV/nonce is exactly 12 bytes (96 bits), randomly generated per record
  - Auth tag is 16 bytes (128 bits)
  - Key MUST be zeroed after use via secure_zero_key()
  - Key MUST NOT appear in any log output
"""

import os
import ctypes
import logging
from typing import Tuple

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

logger = logging.getLogger(__name__)

# Constants
AES_KEY_BYTES = 32      # 256-bit key
AES_IV_BYTES = 12       # 96-bit nonce
AES_TAG_BYTES = 16      # 128-bit auth tag (appended by AESGCM)


def validate_key(key: bytes) -> None:
    """Validate AES-256 key is exactly 32 bytes. Raises ValueError."""
    if not isinstance(key, bytes) or len(key) != AES_KEY_BYTES:
        raise ValueError(f"Encryption key must be exactly {AES_KEY_BYTES} bytes")


def encrypt_text(plaintext: str, key: bytes) -> Tuple[bytes, bytes, bytes]:
    """
    Encrypt plaintext with AES-256-GCM.

    Args:
        plaintext: UTF-8 text to encrypt
        key: 32-byte AES-256 key

    Returns:
        (ciphertext, iv, auth_tag) — all as bytes

    The AESGCM implementation appends the 16-byte auth tag to ciphertext.
    We split it out for explicit storage.
    """
    validate_key(key)
    iv = os.urandom(AES_IV_BYTES)
    aes = AESGCM(key)
    # AESGCM.encrypt returns ciphertext + tag concatenated
    ct_with_tag = aes.encrypt(iv, plaintext.encode("utf-8"), None)
    # Split: everything except last 16 bytes is ciphertext, last 16 is tag
    ciphertext = ct_with_tag[:-AES_TAG_BYTES]
    auth_tag = ct_with_tag[-AES_TAG_BYTES:]
    return ciphertext, iv, auth_tag


def decrypt_text(ciphertext: bytes, iv: bytes, auth_tag: bytes, key: bytes) -> str:
    """
    Decrypt AES-256-GCM ciphertext back to plaintext.

    Args:
        ciphertext: encrypted bytes
        iv: 12-byte nonce used during encryption
        auth_tag: 16-byte authentication tag
        key: 32-byte AES-256 key

    Returns:
        Decrypted UTF-8 string

    Raises:
        cryptography.exceptions.InvalidTag: if auth tag verification fails
        ValueError: if key is invalid
    """
    validate_key(key)
    aes = AESGCM(key)
    # Reconstruct the combined ciphertext+tag that AESGCM expects
    ct_with_tag = ciphertext + auth_tag
    plaintext_bytes = aes.decrypt(iv, ct_with_tag, None)
    return plaintext_bytes.decode("utf-8")


def secure_zero_key(key: bytearray) -> None:
    """
    Securely zero a key from memory using ctypes.memset.

    IMPORTANT: Only works on mutable bytearray, not immutable bytes.
    Callers must convert bytes to bytearray before zeroing:

        key_ba = bytearray(key_bytes)
        # ... use key_ba ...
        secure_zero_key(key_ba)

    This is a best-effort defense-in-depth measure. Python's garbage
    collector may retain copies; the primary security boundary is
    TLS transport + never persisting the key.
    """
    if not isinstance(key, bytearray):
        logger.warning("secure_zero_key called with non-bytearray; cannot zero immutable bytes")
        return
    if len(key) == 0:
        return
    ctypes.memset(ctypes.addressof((ctypes.c_char * len(key)).from_buffer(key)), 0, len(key))


def decode_key_from_base64(b64_key: str) -> bytes:
    """Decode a base64-encoded encryption key and validate length."""
    import base64
    try:
        key = base64.b64decode(b64_key)
    except Exception:
        raise ValueError("Invalid base64 encoding for encryption key")
    validate_key(key)
    return key


def key_fingerprint(key: bytes) -> str:
    """
    Derive a non-reversible fingerprint of an encryption key for integrity checks.

    Used to detect when an update is attempted with a key that does not match the
    key the record was originally encrypted with (e.g. a device that hasn't
    restored the user's passphrase). The fingerprint is stored alongside the
    ciphertext; it never reveals the key (SHA-256 of 256-bit random input is not
    reversible) and is safe to persist.
    """
    import hashlib
    validate_key(key)
    return hashlib.sha256(key).hexdigest()


# ============================================================================
# BYTEA / Base64 transport helpers
# PostgREST stores BYTEA as hex strings (\x...).
# Frontend sends/receives base64. These helpers convert between formats.
# ============================================================================

def b64_to_bytea_hex(b64_str: str) -> str:
    """Convert base64 string to PostgreSQL BYTEA hex format (\\x...)."""
    import base64
    raw = base64.b64decode(b64_str)
    return "\\x" + raw.hex()


def bytea_hex_to_bytes(hex_str: str) -> bytes:
    """Convert PostgreSQL BYTEA hex format (\\x...) to raw bytes for decryption."""
    if hex_str and hex_str.startswith("\\x"):
        return bytes.fromhex(hex_str[2:])
    elif hex_str:
        return bytes.fromhex(hex_str)
    return b""


def bytea_hex_to_b64(hex_str: str) -> str:
    """Convert PostgreSQL BYTEA hex format (\\x...) to base64 string."""
    import base64
    if hex_str and hex_str.startswith("\\x"):
        raw = bytes.fromhex(hex_str[2:])
    elif hex_str:
        raw = bytes.fromhex(hex_str)
    else:
        return ""
    return base64.b64encode(raw).decode("ascii")

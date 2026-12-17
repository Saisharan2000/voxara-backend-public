"""
Tests for AES-256-GCM encryption utilities and security invariants.

Covers:
  - Round-trip encrypt/decrypt
  - Key validation
  - Auth tag integrity (tampered data rejected)
  - Key zeroing
  - BYTEA conversion helpers
  - Key not leaked in logs or error traces
"""

import base64
import logging
import os
import traceback

import pytest

from core.encryption import (
    AES_IV_BYTES,
    AES_KEY_BYTES,
    AES_TAG_BYTES,
    decrypt_text,
    encrypt_text,
    validate_key,
    secure_zero_key,
    decode_key_from_base64,
    key_fingerprint,
    b64_to_bytea_hex,
    bytea_hex_to_b64,
    bytea_hex_to_bytes,
)


# ── Fixtures ──────────────────────────────────────────────────────────────

@pytest.fixture
def aes_key() -> bytes:
    return os.urandom(AES_KEY_BYTES)


@pytest.fixture
def sample_text() -> str:
    return "This is a voice note about quantum computing and black holes."


# ── Round-trip tests ──────────────────────────────────────────────────────

class TestRoundTrip:
    def test_encrypt_decrypt_roundtrip(self, aes_key, sample_text):
        ct, iv, tag = encrypt_text(sample_text, aes_key)
        decrypted = decrypt_text(ct, iv, tag, aes_key)
        assert decrypted == sample_text

    def test_different_ivs_per_call(self, aes_key, sample_text):
        """Each encryption must produce a unique IV."""
        _, iv1, _ = encrypt_text(sample_text, aes_key)
        _, iv2, _ = encrypt_text(sample_text, aes_key)
        assert iv1 != iv2

    def test_unicode_roundtrip(self, aes_key):
        text = "Voix en francais, Stimme auf Deutsch"
        ct, iv, tag = encrypt_text(text, aes_key)
        assert decrypt_text(ct, iv, tag, aes_key) == text

    def test_empty_string(self, aes_key):
        ct, iv, tag = encrypt_text("", aes_key)
        assert decrypt_text(ct, iv, tag, aes_key) == ""

    def test_long_text(self, aes_key):
        text = "A" * 100_000
        ct, iv, tag = encrypt_text(text, aes_key)
        assert decrypt_text(ct, iv, tag, aes_key) == text


# ── Key validation ────────────────────────────────────────────────────────

class TestKeyValidation:
    def test_valid_key(self, aes_key):
        validate_key(aes_key)  # Should not raise

    def test_short_key_rejected(self):
        with pytest.raises(ValueError):
            validate_key(os.urandom(16))

    def test_long_key_rejected(self):
        with pytest.raises(ValueError):
            validate_key(os.urandom(64))

    def test_non_bytes_rejected(self):
        with pytest.raises(ValueError):
            validate_key("not bytes")  # type: ignore


# ── Auth tag integrity ────────────────────────────────────────────────────

class TestIntegrity:
    def test_tampered_ciphertext_rejected(self, aes_key, sample_text):
        ct, iv, tag = encrypt_text(sample_text, aes_key)
        tampered = bytearray(ct)
        tampered[0] ^= 0xFF
        with pytest.raises(Exception):  # InvalidTag
            decrypt_text(bytes(tampered), iv, tag, aes_key)

    def test_tampered_tag_rejected(self, aes_key, sample_text):
        ct, iv, tag = encrypt_text(sample_text, aes_key)
        tampered_tag = bytearray(tag)
        tampered_tag[0] ^= 0xFF
        with pytest.raises(Exception):
            decrypt_text(ct, iv, bytes(tampered_tag), aes_key)

    def test_wrong_key_rejected(self, sample_text):
        key1 = os.urandom(AES_KEY_BYTES)
        key2 = os.urandom(AES_KEY_BYTES)
        ct, iv, tag = encrypt_text(sample_text, key1)
        with pytest.raises(Exception):
            decrypt_text(ct, iv, tag, key2)


# ── Key zeroing ───────────────────────────────────────────────────────────

class TestKeyZeroing:
    def test_secure_zero_key(self):
        key_ba = bytearray(os.urandom(AES_KEY_BYTES))
        assert any(b != 0 for b in key_ba)
        secure_zero_key(key_ba)
        assert all(b == 0 for b in key_ba)

    def test_zero_immutable_bytes_warns(self, caplog):
        with caplog.at_level(logging.WARNING):
            secure_zero_key(os.urandom(AES_KEY_BYTES))  # type: ignore — bytes, not bytearray
        assert "non-bytearray" in caplog.text


# ── Base64 / BYTEA conversion helpers ─────────────────────────────────────

class TestConversions:
    def test_decode_key_from_base64(self, aes_key):
        b64 = base64.b64encode(aes_key).decode()
        assert decode_key_from_base64(b64) == aes_key

    def test_decode_bad_base64(self):
        with pytest.raises(ValueError):
            decode_key_from_base64("not-valid-base64!!!")

    def test_decode_wrong_length(self):
        short_key = base64.b64encode(os.urandom(16)).decode()
        with pytest.raises(ValueError):
            decode_key_from_base64(short_key)

    def test_b64_to_bytea_hex_roundtrip(self, aes_key, sample_text):
        ct, iv, tag = encrypt_text(sample_text, aes_key)
        ct_b64 = base64.b64encode(ct).decode()
        hex_str = b64_to_bytea_hex(ct_b64)
        assert hex_str.startswith("\\x")
        back_b64 = bytea_hex_to_b64(hex_str)
        assert back_b64 == ct_b64

    def test_bytea_hex_to_bytes(self, aes_key, sample_text):
        ct, iv, tag = encrypt_text(sample_text, aes_key)
        ct_b64 = base64.b64encode(ct).decode()
        hex_str = b64_to_bytea_hex(ct_b64)
        raw_bytes = bytea_hex_to_bytes(hex_str)
        assert raw_bytes == ct

    def test_bytea_hex_to_bytes_empty(self):
        assert bytea_hex_to_bytes("") == b""


# ── Key fingerprint (integrity guard, migration 048) ──────────────────────

class TestKeyFingerprint:
    def test_fingerprint_is_deterministic(self, aes_key):
        assert key_fingerprint(aes_key) == key_fingerprint(aes_key)

    def test_different_keys_produce_different_fingerprints(self):
        k1 = os.urandom(AES_KEY_BYTES)
        k2 = os.urandom(AES_KEY_BYTES)
        assert key_fingerprint(k1) != key_fingerprint(k2)

    def test_fingerprint_is_sha256_hex(self, aes_key):
        import hashlib
        fp = key_fingerprint(aes_key)
        assert fp == hashlib.sha256(aes_key).hexdigest()
        assert len(fp) == 64
        int(fp, 16)  # valid hex

    def test_fingerprint_does_not_reveal_key(self, aes_key):
        fp = key_fingerprint(aes_key)
        assert aes_key.hex() not in fp
        assert base64.b64encode(aes_key).decode() not in fp

    def test_fingerprint_rejects_wrong_length_key(self):
        with pytest.raises(ValueError):
            key_fingerprint(os.urandom(16))


# ── Security: key not in logs or traces ───────────────────────────────────

class TestKeyNotLeaked:
    def test_key_not_in_error_trace(self):
        key = os.urandom(AES_KEY_BYTES)
        key_b64 = base64.b64encode(key).decode()
        key_hex = key.hex()

        try:
            # Trigger an error with key in scope
            ct, iv, tag = encrypt_text("test", key)
            decrypt_text(ct, iv, b"\x00" * AES_TAG_BYTES, key)
        except Exception:
            tb = traceback.format_exc()
            assert key_b64 not in tb, "Base64 key found in traceback"
            assert key_hex not in tb, "Hex key found in traceback"

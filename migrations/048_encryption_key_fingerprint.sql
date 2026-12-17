-- Migration 048: Encryption Key Fingerprint (integrity guard)
--
-- Adds a non-reversible fingerprint of the encryption key alongside each
-- encrypted record. The fingerprint is SHA-256 of the 256-bit key, computed
-- server-side from the key supplied on each encrypted write.
--
-- Purpose: detect and reject updates attempted with a key that does NOT match
-- the key a record was originally encrypted with (e.g. a device that has not
-- restored the user's passphrase, or generated a fresh key). Without this, a
-- non-matching key could silently overwrite the original ciphertext and destroy
-- the note's content irrecoverably.
--
-- Behaviour:
--   - CREATE of an encrypted record stores the fingerprint.
--   - UPDATE compares the incoming key's fingerprint to the stored one:
--       * match    -> allowed
--       * mismatch -> rejected (HTTP 409)
--       * no stored fingerprint (legacy record) -> adopt incoming fingerprint
--         (trust-on-first-use); paired with the client-side decryption guard.
--
-- Additive only. SHA-256 hex is 64 chars; column is nullable for legacy rows.

ALTER TABLE transcripts
    ADD COLUMN IF NOT EXISTS encryption_key_fingerprint TEXT;

ALTER TABLE knowledge_nodes
    ADD COLUMN IF NOT EXISTS encryption_key_fingerprint TEXT;

-- No new GRANTs/RLS needed: additive columns on existing tables inherit the
-- tables' current grants and row-level policies.

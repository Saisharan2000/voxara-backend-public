-- Migration 045: Encrypted Search Terms
-- Adds AES-256-GCM encrypted search term columns to transcripts and knowledge_nodes.
--
-- Search terms are extracted on-device (transcripts) or by LLM (knowledge_nodes),
-- encrypted with the user's key, and stored as opaque blobs.
-- Keyword search decrypts client-side; server never sees plaintext terms.
--
-- See: docs/VOXARA_BRAND_PRINCIPLES.md — Principle 2 (User-Held Keys)

-- ============================================================
-- PART 1: Encrypted search terms on transcripts table
-- ============================================================

ALTER TABLE transcripts ADD COLUMN IF NOT EXISTS encrypted_search_terms BYTEA;
ALTER TABLE transcripts ADD COLUMN IF NOT EXISTS search_terms_iv BYTEA;
ALTER TABLE transcripts ADD COLUMN IF NOT EXISTS search_terms_auth_tag BYTEA;

-- ============================================================
-- PART 2: Encrypted search terms on knowledge_nodes table
-- ============================================================

ALTER TABLE knowledge_nodes ADD COLUMN IF NOT EXISTS encrypted_search_terms BYTEA;
ALTER TABLE knowledge_nodes ADD COLUMN IF NOT EXISTS search_terms_iv BYTEA;
ALTER TABLE knowledge_nodes ADD COLUMN IF NOT EXISTS search_terms_auth_tag BYTEA;

-- ============================================================
-- NOTES:
-- - Blobs are small (~1-2KB per record, max 30 terms per transcript).
-- - No index needed on BYTEA columns (server cannot query encrypted data).
-- - Keyword matching happens client-side after frontend decrypts terms.
-- - NULL means no search terms extracted yet (legacy or failed extraction).
-- ============================================================

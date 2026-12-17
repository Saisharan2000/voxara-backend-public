-- Migration 044: Transcript Encryption Infrastructure
-- Part of v1.0 Server-Side Encryption feature.
--
-- Adds AES-256-GCM encryption columns to transcripts and knowledge_nodes tables.
-- Also formally documents 4 columns that were previously added via SQL editor
-- (enhanced_transcript, enhancement_status, enhanced_at, cleanup_scheduled_at)
-- by adding them with IF NOT EXISTS guards.
--
-- Pre-requisite: All existing transcript/knowledge data has been wiped
-- (approved data migration wipe — 37 transcripts, 75 knowledge nodes).

-- ============================================================
-- PART 1: Ensure previously-manual enhance columns exist
-- (these were added via SQL editor for Stage 4 enhance flow,
--  but had no migration file — adding IF NOT EXISTS for safety)
-- ============================================================

ALTER TABLE transcripts ADD COLUMN IF NOT EXISTS enhanced_transcript TEXT;
ALTER TABLE transcripts ADD COLUMN IF NOT EXISTS enhancement_status TEXT
    CHECK (enhancement_status IN ('pending', 'processing', 'complete', 'failed'));
ALTER TABLE transcripts ADD COLUMN IF NOT EXISTS enhanced_at TIMESTAMPTZ;
ALTER TABLE transcripts ADD COLUMN IF NOT EXISTS cleanup_scheduled_at TIMESTAMPTZ;

-- ============================================================
-- PART 2: Encryption columns on transcripts table
-- AES-256-GCM: 256-bit key, 96-bit IV/nonce, 128-bit auth tag
-- ============================================================

-- Encrypted transcript text (replaces raw_text/edited_text for new records)
ALTER TABLE transcripts ADD COLUMN IF NOT EXISTS encrypted_text BYTEA;
ALTER TABLE transcripts ADD COLUMN IF NOT EXISTS encryption_iv BYTEA;
ALTER TABLE transcripts ADD COLUMN IF NOT EXISTS encryption_auth_tag BYTEA;

-- Encrypted enhanced transcript (replaces enhanced_transcript for new records)
ALTER TABLE transcripts ADD COLUMN IF NOT EXISTS encrypted_enhanced_text BYTEA;
ALTER TABLE transcripts ADD COLUMN IF NOT EXISTS enhanced_iv BYTEA;
ALTER TABLE transcripts ADD COLUMN IF NOT EXISTS enhanced_auth_tag BYTEA;

-- Flag to distinguish encrypted vs legacy unencrypted records
ALTER TABLE transcripts ADD COLUMN IF NOT EXISTS is_encrypted BOOLEAN NOT NULL DEFAULT FALSE;

-- ============================================================
-- PART 3: Encryption columns on knowledge_nodes table
-- Same AES-256-GCM scheme for extracted knowledge content
-- ============================================================

ALTER TABLE knowledge_nodes ADD COLUMN IF NOT EXISTS encrypted_content BYTEA;
ALTER TABLE knowledge_nodes ADD COLUMN IF NOT EXISTS content_iv BYTEA;
ALTER TABLE knowledge_nodes ADD COLUMN IF NOT EXISTS content_auth_tag BYTEA;
ALTER TABLE knowledge_nodes ADD COLUMN IF NOT EXISTS is_encrypted BOOLEAN NOT NULL DEFAULT FALSE;

-- ============================================================
-- PART 4: Index for filtering encrypted vs unencrypted records
-- ============================================================

CREATE INDEX IF NOT EXISTS idx_transcripts_is_encrypted
    ON transcripts (is_encrypted) WHERE is_encrypted = TRUE;

CREATE INDEX IF NOT EXISTS idx_knowledge_nodes_is_encrypted
    ON knowledge_nodes (is_encrypted) WHERE is_encrypted = TRUE;

-- ============================================================
-- NOTES:
-- - raw_text and edited_text columns are PRESERVED for rollback safety.
--   They will be dropped in v1.1 after encryption is verified stable.
-- - New records will have is_encrypted=TRUE with encrypted_text populated.
-- - Legacy columns (raw_text, edited_text, content) will be NULL for
--   encrypted records.
-- - enhanced_transcript column preserved similarly; new enhance results
--   go into encrypted_enhanced_text.
-- ============================================================

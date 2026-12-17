-- Migration 009: Transcripts Table Enhancement
-- Purpose: Add Track 7 fields to existing transcripts table
-- Part of: Track 7 - Database Schema Foundation
-- Date: February 8, 2026
-- Note: Transcripts table already exists; this migration ADDS Track 7 columns

-- ============================================================================
-- ADD TRACK 7 COLUMNS TO EXISTING TRANSCRIPTS TABLE
-- ============================================================================

-- Add audio storage fields
ALTER TABLE transcripts 
ADD COLUMN IF NOT EXISTS audio_url TEXT,
ADD COLUMN IF NOT EXISTS audio_duration_seconds INTEGER;

-- Add raw/edited text distinction (keep existing 'content' column for backward compat)
ALTER TABLE transcripts 
ADD COLUMN IF NOT EXISTS raw_text TEXT,
ADD COLUMN IF NOT EXISTS edited_text TEXT;

-- Add soft-delete support
ALTER TABLE transcripts 
ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ;

-- Add full-text search vector (auto-generated)
ALTER TABLE transcripts 
ADD COLUMN IF NOT EXISTS search_vector tsvector 
    GENERATED ALWAYS AS (
        to_tsvector('english', COALESCE(edited_text, raw_text, content, ''))
    ) STORED;

-- ============================================================================
-- ADD CONSTRAINTS
-- ============================================================================

DO $$
BEGIN
    -- Audio duration must be positive
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint 
        WHERE conname = 'transcripts_audio_duration_positive'
    ) THEN
        ALTER TABLE transcripts 
        ADD CONSTRAINT transcripts_audio_duration_positive 
            CHECK (audio_duration_seconds IS NULL OR audio_duration_seconds > 0);
    END IF;
    
    -- Soft-delete consistency
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint 
        WHERE conname = 'transcripts_deleted_at_consistency'
    ) THEN
        ALTER TABLE transcripts 
        ADD CONSTRAINT transcripts_deleted_at_consistency 
            CHECK ((is_deleted = TRUE AND deleted_at IS NOT NULL) OR 
                   (is_deleted = FALSE AND deleted_at IS NULL));
    END IF;
END$$;

-- ============================================================================
-- ADD INDEXES
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_transcripts_is_deleted ON transcripts(is_deleted) WHERE is_deleted = FALSE;
CREATE INDEX IF NOT EXISTS idx_transcripts_search_vector ON transcripts USING GIN(search_vector);
CREATE INDEX IF NOT EXISTS idx_transcripts_created_at_desc ON transcripts(created_at DESC);

-- ============================================================================
-- UPDATE RLS POLICIES (exclude deleted transcripts from SELECT)
-- ============================================================================

-- Drop existing policy if it doesn't handle is_deleted
DROP POLICY IF EXISTS transcripts_select_own ON transcripts;

-- Recreate with is_deleted filter
CREATE POLICY transcripts_select_own ON transcripts
    FOR SELECT
    USING (
        user_id IN (SELECT id FROM users WHERE supabase_user_id = auth.uid())
        AND is_deleted = FALSE
    );

-- Allow soft-delete updates
DROP POLICY IF EXISTS transcripts_soft_delete ON transcripts;
CREATE POLICY transcripts_soft_delete ON transcripts
    FOR UPDATE
    USING (
        user_id IN (SELECT id FROM users WHERE supabase_user_id = auth.uid())
        AND is_deleted = FALSE
    )
    WITH CHECK (is_deleted = TRUE AND deleted_at IS NOT NULL);

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON COLUMN transcripts.raw_text IS 'Original transcription from Deepgram (immutable)';
COMMENT ON COLUMN transcripts.edited_text IS 'User-edited text (NULL = no edits)';
COMMENT ON COLUMN transcripts.search_vector IS 'Full-text search index (auto-generated)';
COMMENT ON COLUMN transcripts.is_deleted IS 'Soft-delete flag (true = in trash)';

-- ============================================================================
-- VERIFICATION
-- ============================================================================

DO $$
DECLARE
    col_count INTEGER;
BEGIN
    SELECT COUNT(*) INTO col_count
    FROM information_schema.columns
    WHERE table_name = 'transcripts'
    AND column_name IN ('audio_url', 'is_deleted', 'search_vector', 'raw_text');
    
    RAISE NOTICE 'Migration 009 complete: % Track 7 columns added to transcripts', col_count;
END$$;

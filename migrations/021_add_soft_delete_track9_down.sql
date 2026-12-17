-- Migration 021 Rollback: Remove Soft-Delete Columns for Track 9
-- Purpose: Rollback soft-delete columns from Track 9 tables
-- Date: February 12, 2026

-- ============================================================================
-- ROLLBACK TRANSCRIPTS TABLE
-- ============================================================================

-- Remove indexes
DROP INDEX IF EXISTS idx_transcripts_is_deleted;

-- Remove columns
ALTER TABLE transcripts 
DROP COLUMN IF EXISTS is_deleted,
DROP COLUMN IF EXISTS deleted_at;

-- ============================================================================
-- ROLLBACK KNOWLEDGE_CONNECTIONS TABLE
-- ============================================================================

-- Remove indexes
DROP INDEX IF EXISTS idx_knowledge_connections_is_deleted;

-- Remove columns
ALTER TABLE knowledge_connections 
DROP COLUMN IF EXISTS is_deleted,
DROP COLUMN IF EXISTS deleted_at,
DROP COLUMN IF EXISTS updated_at;

-- ============================================================================
-- VERIFICATION
-- ============================================================================

DO $$
BEGIN
    RAISE NOTICE 'Migration 021 rollback completed successfully!';
    RAISE NOTICE '  - Removed transcripts soft-delete columns';
    RAISE NOTICE '  - Removed knowledge_connections soft-delete columns';
END $$;

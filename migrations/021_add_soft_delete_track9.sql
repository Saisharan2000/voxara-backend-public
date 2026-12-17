-- Migration 021: Add Soft-Delete Columns for Track 9
-- Purpose: Add is_deleted and deleted_at columns to Track 9 tables (transcripts, knowledge_connections)
-- Part of: Track 9 - Knowledge Agent Backend
-- Date: February 12, 2026

-- ============================================================================
-- UPDATE TRANSCRIPTS TABLE
-- ============================================================================

-- Add soft-delete columns to transcripts table
ALTER TABLE transcripts 
ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN DEFAULT FALSE NOT NULL,
ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP WITH TIME ZONE;

-- Add comment for clarity
COMMENT ON COLUMN transcripts.is_deleted IS 'Soft-delete flag - TRUE when transcript is deleted but recoverable from trash';
COMMENT ON COLUMN transcripts.deleted_at IS 'Timestamp when transcript was soft-deleted';

-- Add index for efficient filtering of non-deleted transcripts
CREATE INDEX IF NOT EXISTS idx_transcripts_is_deleted ON transcripts(is_deleted) WHERE is_deleted = FALSE;

-- ============================================================================
-- UPDATE KNOWLEDGE_CONNECTIONS TABLE
-- ============================================================================

-- Add soft-delete columns to knowledge_connections table
ALTER TABLE knowledge_connections 
ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN DEFAULT FALSE NOT NULL,
ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP WITH TIME ZONE,
ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW();

-- Add comment for clarity
COMMENT ON COLUMN knowledge_connections.is_deleted IS 'Soft-delete flag - TRUE when connection is deleted but recoverable from trash';
COMMENT ON COLUMN knowledge_connections.deleted_at IS 'Timestamp when connection was soft-deleted';
COMMENT ON COLUMN knowledge_connections.updated_at IS 'Last update timestamp (for audit trail)';

-- Add index for efficient filtering of non-deleted connections
CREATE INDEX IF NOT EXISTS idx_knowledge_connections_is_deleted ON knowledge_connections(is_deleted) WHERE is_deleted = FALSE;

-- ============================================================================
-- VERIFICATION
-- ============================================================================

-- Verify columns were added
DO $$
BEGIN
    -- Check transcripts.is_deleted exists
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns 
        WHERE table_name = 'transcripts' 
        AND column_name = 'is_deleted'
    ) THEN
        RAISE EXCEPTION 'Migration 021 failed: transcripts.is_deleted column not found';
    END IF;
    
    -- Check transcripts.deleted_at exists
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns 
        WHERE table_name = 'transcripts' 
        AND column_name = 'deleted_at'
    ) THEN
        RAISE EXCEPTION 'Migration 021 failed: transcripts.deleted_at column not found';
    END IF;
    
    -- Check knowledge_connections.is_deleted exists
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns 
        WHERE table_name = 'knowledge_connections' 
        AND column_name = 'is_deleted'
    ) THEN
        RAISE EXCEPTION 'Migration 021 failed: knowledge_connections.is_deleted column not found';
    END IF;
    
    -- Check knowledge_connections.deleted_at exists
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns 
        WHERE table_name = 'knowledge_connections' 
        AND column_name = 'deleted_at'
    ) THEN
        RAISE EXCEPTION 'Migration 021 failed: knowledge_connections.deleted_at column not found';
    END IF;
    
    -- Check knowledge_connections.updated_at exists
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns 
        WHERE table_name = 'knowledge_connections' 
        AND column_name = 'updated_at'
    ) THEN
        RAISE EXCEPTION 'Migration 021 failed: knowledge_connections.updated_at column not found';
    END IF;
    
    RAISE NOTICE 'Migration 021 completed successfully!';
    RAISE NOTICE '  - transcripts.is_deleted: ✓';
    RAISE NOTICE '  - transcripts.deleted_at: ✓';
    RAISE NOTICE '  - knowledge_connections.is_deleted: ✓';
    RAISE NOTICE '  - knowledge_connections.deleted_at: ✓';
    RAISE NOTICE '  - knowledge_connections.updated_at: ✓';
END $$;

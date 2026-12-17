-- Migration 013: Trash Table (Unified Soft-Delete System)
-- Purpose: Soft-deleted entities awaiting 30-day purge
-- Part of: Track 7 - Database Schema Foundation
-- Date: February 8, 2026

-- ============================================================================
-- CREATE TRASH TABLE
-- ============================================================================

CREATE TABLE IF NOT EXISTS trash (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    
    -- Deleted entity reference
    entity_type TEXT NOT NULL, -- 'transcript', 'knowledge_node', 'document', 'connection'
    entity_id UUID NOT NULL,
    entity_title TEXT, -- For display in trash UI
    
    -- Deletion metadata
    deleted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_by UUID REFERENCES users(id) ON DELETE SET NULL, -- Who deleted it
    deletion_reason TEXT, -- Optional: "Duplicate", "Outdated"
    
    -- Purge schedule
    purge_at TIMESTAMPTZ NOT NULL DEFAULT (NOW() + INTERVAL '30 days'),
    
    -- Original data snapshot (for restoration)
    original_data JSONB NOT NULL,
    
    -- Constraints
    CONSTRAINT trash_entity_type_valid 
        CHECK (entity_type IN ('transcript', 'knowledge_node', 'document', 'connection', 'session')),
    CONSTRAINT trash_purge_after_deletion 
        CHECK (purge_at > deleted_at)
);

-- ============================================================================
-- INDEXES
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_trash_user_id ON trash(user_id);
CREATE INDEX IF NOT EXISTS idx_trash_deleted_at ON trash(deleted_at DESC);
CREATE INDEX IF NOT EXISTS idx_trash_purge_at ON trash(purge_at); -- For purge job (scans WHERE purge_at <= NOW() at runtime)
CREATE INDEX IF NOT EXISTS idx_trash_entity ON trash(entity_type, entity_id); -- For restoration lookup
CREATE INDEX IF NOT EXISTS idx_trash_entity_type ON trash(entity_type);

-- ============================================================================
-- ROW LEVEL SECURITY
-- ============================================================================

ALTER TABLE trash ENABLE ROW LEVEL SECURITY;

-- Users see only their own trash
DROP POLICY IF EXISTS trash_user_select ON trash;
CREATE POLICY trash_user_select ON trash
    FOR SELECT
    USING (user_id IN (SELECT id FROM users WHERE supabase_user_id = auth.uid()));

DROP POLICY IF EXISTS trash_user_insert ON trash;
CREATE POLICY trash_user_insert ON trash
    FOR INSERT
    WITH CHECK (
        user_id IN (SELECT id FROM users WHERE supabase_user_id = auth.uid()) OR
        deleted_by IN (SELECT id FROM users WHERE supabase_user_id = auth.uid())
    );

DROP POLICY IF EXISTS trash_user_delete ON trash;
CREATE POLICY trash_user_delete ON trash
    FOR DELETE
    USING (user_id IN (SELECT id FROM users WHERE supabase_user_id = auth.uid())); -- For manual permanent delete

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON TABLE trash IS 'Soft-deleted entities awaiting 30-day purge';
COMMENT ON COLUMN trash.entity_type IS 'Type of deleted entity: transcript, knowledge_node, document, connection, session';
COMMENT ON COLUMN trash.original_data IS 'Full JSON snapshot for restoration';
COMMENT ON COLUMN trash.purge_at IS 'Auto-delete date (30 days after deletion by default)';

-- ============================================================================
-- VERIFICATION
-- ============================================================================

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'trash') THEN
        RAISE NOTICE 'Migration 013 complete: trash table created';
    END IF;
END$$;

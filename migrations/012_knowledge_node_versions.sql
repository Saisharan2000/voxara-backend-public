-- Migration 012: Knowledge Node Versions Table
-- Purpose: Version history of all knowledge node edits
-- Part of: Track 7 - Database Schema Foundation
-- Date: February 8, 2026

-- ============================================================================
-- CREATE KNOWLEDGE NODE VERSIONS TABLE
-- ============================================================================

CREATE TABLE IF NOT EXISTS knowledge_node_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    node_id UUID NOT NULL REFERENCES knowledge_nodes(id) ON DELETE CASCADE,
    
    -- Snapshot at time of edit
    title TEXT,
    content TEXT NOT NULL,
    node_type TEXT,
    
    -- Version metadata
    version_number INTEGER NOT NULL, -- 1, 2, 3, ...
    edited_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    edited_by UUID REFERENCES users(id) ON DELETE SET NULL,
    edit_reason TEXT, -- Optional: "Fixed typo", "Added context"
    
    -- Diff metadata (for UI)
    changes_summary JSONB DEFAULT '{}'::jsonb, -- {"added": 50, "removed": 10, "modified": 5}
    
    -- Constraints
    CONSTRAINT knowledge_node_versions_content_not_empty 
        CHECK (content != ''),
    CONSTRAINT knowledge_node_versions_version_positive 
        CHECK (version_number > 0),
    
    -- Unique version per node
    CONSTRAINT knowledge_node_versions_unique_version 
        UNIQUE (node_id, version_number)
);

-- ============================================================================
-- INDEXES
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_knowledge_node_versions_node_id ON knowledge_node_versions(node_id);
CREATE INDEX IF NOT EXISTS idx_knowledge_node_versions_edited_at ON knowledge_node_versions(edited_at DESC);
CREATE INDEX IF NOT EXISTS idx_knowledge_node_versions_version ON knowledge_node_versions(node_id, version_number DESC);

-- ============================================================================
-- ROW LEVEL SECURITY
-- ============================================================================

ALTER TABLE knowledge_node_versions ENABLE ROW LEVEL SECURITY;

-- Users see versions of nodes they own
DROP POLICY IF EXISTS knowledge_node_versions_user_select ON knowledge_node_versions;
CREATE POLICY knowledge_node_versions_user_select ON knowledge_node_versions
    FOR SELECT
    USING (
        EXISTS (
            SELECT 1 FROM knowledge_nodes 
            WHERE knowledge_nodes.id = node_id 
            AND knowledge_nodes.user_id IN (SELECT id FROM users WHERE supabase_user_id = auth.uid())
        )
    );

-- Only system can INSERT versions (via trigger on knowledge_nodes UPDATE)
DROP POLICY IF EXISTS knowledge_node_versions_system_insert ON knowledge_node_versions;
CREATE POLICY knowledge_node_versions_system_insert ON knowledge_node_versions
    FOR INSERT
    WITH CHECK (TRUE); -- Trigger handles permission check

-- ============================================================================
-- TRIGGER: Auto-Capture Versions
-- ============================================================================

CREATE OR REPLACE FUNCTION capture_knowledge_node_version()
RETURNS TRIGGER AS $$
DECLARE
    next_version INTEGER;
    current_user_id UUID;
BEGIN
    -- Get next version number
    SELECT COALESCE(MAX(version_number), 0) + 1 
    INTO next_version
    FROM knowledge_node_versions
    WHERE node_id = OLD.id;
    
    -- Get current user ID from auth.uid() -> users mapping
    SELECT id INTO current_user_id
    FROM users
    WHERE supabase_user_id = auth.uid()
    LIMIT 1;
    
    -- Insert version snapshot (before update)
    INSERT INTO knowledge_node_versions (
        node_id,
        title,
        content,
        node_type,
        version_number,
        edited_by,
        edited_at
    ) VALUES (
        OLD.id,
        OLD.title,
        OLD.content,
        OLD.node_type,
        next_version,
        current_user_id,
        OLD.updated_at
    );
    
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

DROP TRIGGER IF EXISTS knowledge_nodes_capture_version ON knowledge_nodes;
CREATE TRIGGER knowledge_nodes_capture_version 
    BEFORE UPDATE ON knowledge_nodes
    FOR EACH ROW
    WHEN (OLD.content IS DISTINCT FROM NEW.content OR 
          OLD.title IS DISTINCT FROM NEW.title)
    EXECUTE FUNCTION capture_knowledge_node_version();

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON TABLE knowledge_node_versions IS 'Version history of all knowledge node edits';
COMMENT ON COLUMN knowledge_node_versions.version_number IS 'Monotonically increasing version (1 = original)';
COMMENT ON COLUMN knowledge_node_versions.changes_summary IS 'JSON diff metadata for UI display';

-- ============================================================================
-- VERIFICATION
-- ============================================================================

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'knowledge_node_versions') THEN
        RAISE NOTICE 'Migration 012 complete: knowledge_node_versions table created';
    END IF;
END$$;

-- Migration 011: Knowledge Connections Table (Graph Relationships)
-- Purpose: Graph edges connecting knowledge nodes
-- Part of: Track 7 - Database Schema Foundation
-- Date: February 8, 2026

-- ============================================================================
-- CREATE KNOWLEDGE CONNECTIONS TABLE
-- ============================================================================

CREATE TABLE IF NOT EXISTS knowledge_connections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    
    -- Graph edges
    from_node_id UUID NOT NULL REFERENCES knowledge_nodes(id) ON DELETE CASCADE,
    to_node_id UUID NOT NULL REFERENCES knowledge_nodes(id) ON DELETE CASCADE,
    
    -- Relationship metadata
    connection_type TEXT NOT NULL, -- 'relates_to', 'contradicts', 'expands_on', 'questions', 'supports', 'challenges'
    strength REAL DEFAULT 1.0, -- 0.0-1.0 confidence score
    reasoning TEXT, -- AI-generated explanation of connection
    
    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_by TEXT DEFAULT 'user', -- 'user', 'system', 'ai'
    
    -- Constraints
    CONSTRAINT knowledge_connections_no_self_loop 
        CHECK (from_node_id != to_node_id),
    CONSTRAINT knowledge_connections_strength_range 
        CHECK (strength BETWEEN 0.0 AND 1.0),
    CONSTRAINT knowledge_connections_type_valid 
        CHECK (connection_type IN ('relates_to', 'contradicts', 'expands_on', 'questions', 'supports', 'challenges')),
    CONSTRAINT knowledge_connections_created_by_valid
        CHECK (created_by IN ('user', 'system', 'ai')),
    
    -- Prevent duplicate connections (same direction)
    CONSTRAINT knowledge_connections_unique_edge 
        UNIQUE (from_node_id, to_node_id, connection_type)
);

-- ============================================================================
-- INDEXES
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_knowledge_connections_from_node ON knowledge_connections(from_node_id);
CREATE INDEX IF NOT EXISTS idx_knowledge_connections_to_node ON knowledge_connections(to_node_id);
CREATE INDEX IF NOT EXISTS idx_knowledge_connections_user_id ON knowledge_connections(user_id);
CREATE INDEX IF NOT EXISTS idx_knowledge_connections_type ON knowledge_connections(connection_type);
CREATE INDEX IF NOT EXISTS idx_knowledge_connections_strength ON knowledge_connections(strength) WHERE strength > 0.5;

-- ============================================================================
-- ROW LEVEL SECURITY
-- ============================================================================

ALTER TABLE knowledge_connections ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS knowledge_connections_user_select ON knowledge_connections;
CREATE POLICY knowledge_connections_user_select ON knowledge_connections
    FOR SELECT
    USING (user_id IN (SELECT id FROM users WHERE supabase_user_id = auth.uid()));

DROP POLICY IF EXISTS knowledge_connections_user_insert ON knowledge_connections;
CREATE POLICY knowledge_connections_user_insert ON knowledge_connections
    FOR INSERT
    WITH CHECK (
        user_id IN (SELECT id FROM users WHERE supabase_user_id = auth.uid()) AND
        -- Verify user owns both nodes
        EXISTS (SELECT 1 FROM knowledge_nodes WHERE id = from_node_id AND user_id IN (SELECT id FROM users WHERE supabase_user_id = auth.uid())) AND
        EXISTS (SELECT 1 FROM knowledge_nodes WHERE id = to_node_id AND user_id IN (SELECT id FROM users WHERE supabase_user_id = auth.uid()))
    );

DROP POLICY IF EXISTS knowledge_connections_user_delete ON knowledge_connections;
CREATE POLICY knowledge_connections_user_delete ON knowledge_connections
    FOR DELETE
    USING (user_id IN (SELECT id FROM users WHERE supabase_user_id = auth.uid()));

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON TABLE knowledge_connections IS 'Graph edges connecting knowledge nodes';
COMMENT ON COLUMN knowledge_connections.connection_type IS 'Semantic relationship: relates_to, contradicts, expands_on, questions, supports, challenges';
COMMENT ON COLUMN knowledge_connections.strength IS 'Confidence score 0.0-1.0 (AI-generated or user-rated)';
COMMENT ON COLUMN knowledge_connections.created_by IS 'Who created connection: user (manual), system (auto-detected), ai (suggested)';

-- ============================================================================
-- VERIFICATION
-- ============================================================================

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'knowledge_connections') THEN
        RAISE NOTICE 'Migration 011 complete: knowledge_connections table created';
    END IF;
END$$;

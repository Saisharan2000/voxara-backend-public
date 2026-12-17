-- Migration 010: Knowledge Nodes Table
-- Purpose: Individual knowledge atoms extracted from transcripts
-- Part of: Track 7 - Database Schema Foundation
-- Date: February 8, 2026

-- ============================================================================
-- CREATE KNOWLEDGE NODES TABLE
-- ============================================================================

CREATE TABLE IF NOT EXISTS knowledge_nodes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    
    -- Content
    title TEXT,
    content TEXT NOT NULL,
    node_type TEXT DEFAULT 'note', -- 'note', 'concept', 'question', 'insight'
    
    -- Source tracking
    source_transcript_id UUID REFERENCES transcripts(id) ON DELETE SET NULL,
    source_highlight_start INTEGER,
    source_highlight_end INTEGER,
    
    -- Metadata
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Soft-delete
    is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
    deleted_at TIMESTAMPTZ,
    
    -- Vector embedding for semantic search (1536 dimensions = OpenAI ada-002)
    embedding VECTOR(1536),
    
    -- Full-text search
    search_vector tsvector GENERATED ALWAYS AS (
        to_tsvector('english', COALESCE(title, '') || ' ' || content)
    ) STORED,
    
    -- Constraints
    CONSTRAINT knowledge_nodes_content_not_empty 
        CHECK (content != ''),
    CONSTRAINT knowledge_nodes_deleted_consistency 
        CHECK ((is_deleted = TRUE AND deleted_at IS NOT NULL) OR 
               (is_deleted = FALSE AND deleted_at IS NULL)),
    CONSTRAINT knowledge_nodes_highlight_valid 
        CHECK (
            (source_highlight_start IS NULL AND source_highlight_end IS NULL) OR
            (source_highlight_start IS NOT NULL AND source_highlight_end IS NOT NULL AND 
             source_highlight_end > source_highlight_start)
        ),
    CONSTRAINT knowledge_nodes_type_valid
        CHECK (node_type IN ('note', 'concept', 'question', 'insight', 'task', 'idea'))
);

-- ============================================================================
-- INDEXES
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_knowledge_nodes_user_id ON knowledge_nodes(user_id);
CREATE INDEX IF NOT EXISTS idx_knowledge_nodes_created_at ON knowledge_nodes(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_knowledge_nodes_is_deleted ON knowledge_nodes(is_deleted) WHERE is_deleted = FALSE;
CREATE INDEX IF NOT EXISTS idx_knowledge_nodes_source_transcript ON knowledge_nodes(source_transcript_id);
CREATE INDEX IF NOT EXISTS idx_knowledge_nodes_search_vector ON knowledge_nodes USING GIN(search_vector);
CREATE INDEX IF NOT EXISTS idx_knowledge_nodes_node_type ON knowledge_nodes(node_type);

-- Vector similarity search index (ivfflat for pgvector)
CREATE INDEX IF NOT EXISTS idx_knowledge_nodes_embedding ON knowledge_nodes 
    USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 100);

-- ============================================================================
-- ROW LEVEL SECURITY
-- ============================================================================

ALTER TABLE knowledge_nodes ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS knowledge_nodes_user_select ON knowledge_nodes;
CREATE POLICY knowledge_nodes_user_select ON knowledge_nodes
    FOR SELECT
    USING (
        user_id IN (SELECT id FROM users WHERE supabase_user_id = auth.uid())
        AND is_deleted = FALSE
    );

DROP POLICY IF EXISTS knowledge_nodes_user_insert ON knowledge_nodes;
CREATE POLICY knowledge_nodes_user_insert ON knowledge_nodes
    FOR INSERT
    WITH CHECK (user_id IN (SELECT id FROM users WHERE supabase_user_id = auth.uid()));

DROP POLICY IF EXISTS knowledge_nodes_user_update ON knowledge_nodes;
CREATE POLICY knowledge_nodes_user_update ON knowledge_nodes
    FOR UPDATE
    USING (user_id IN (SELECT id FROM users WHERE supabase_user_id = auth.uid()))
    WITH CHECK (user_id IN (SELECT id FROM users WHERE supabase_user_id = auth.uid()));

-- ============================================================================
-- TRIGGER: Auto-update timestamp
-- ============================================================================

CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS knowledge_nodes_updated_at ON knowledge_nodes;
CREATE TRIGGER knowledge_nodes_updated_at 
    BEFORE UPDATE ON knowledge_nodes
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON TABLE knowledge_nodes IS 'Individual knowledge atoms extracted from transcripts';
COMMENT ON COLUMN knowledge_nodes.node_type IS 'Classification: note, concept, question, insight, task, idea';
COMMENT ON COLUMN knowledge_nodes.embedding IS 'Vector embedding for semantic search (1536-dim OpenAI ada-002)';
COMMENT ON COLUMN knowledge_nodes.source_highlight_start IS 'Character offset in source transcript where node was extracted';

-- ============================================================================
-- VERIFICATION
-- ============================================================================

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'knowledge_nodes') THEN
        RAISE NOTICE 'Migration 010 complete: knowledge_nodes table created';
    END IF;
END$$;

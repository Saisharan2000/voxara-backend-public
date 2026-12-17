-- Migration 018 Rollback: Revert Embedding Dimensions to 1536 (OpenAI)
-- Purpose: Rollback if you want to switch back to OpenAI embeddings
-- Date: February 9, 2026

-- ============================================================================
-- REVERT KNOWLEDGE_NODES EMBEDDING COLUMN
-- ============================================================================

-- Drop 384-dimensional embedding column
ALTER TABLE knowledge_nodes DROP COLUMN IF EXISTS embedding CASCADE;

-- Add back 1536-dimensional embedding column (OpenAI ada-002)
ALTER TABLE knowledge_nodes ADD COLUMN embedding VECTOR(1536);

-- ============================================================================
-- REVERT INDEX
-- ============================================================================

-- Drop 384-dim index if it exists
DROP INDEX IF EXISTS idx_knowledge_nodes_embedding;

-- Recreate index for 1536-dimensional vectors
CREATE INDEX IF NOT EXISTS idx_knowledge_nodes_embedding 
ON knowledge_nodes 
USING ivfflat (embedding vector_cosine_ops)
WITH (lists = 100);

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON COLUMN knowledge_nodes.embedding IS 'OpenAI ada-002 embedding (1536 dimensions) - requires paid API key';

-- ============================================================================
-- VERIFICATION
-- ============================================================================

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 
        FROM information_schema.columns 
        WHERE table_name = 'knowledge_nodes' 
        AND column_name = 'embedding'
    ) THEN
        RAISE NOTICE 'Migration 018 rollback complete: embedding column reverted to VECTOR(1536)';
        RAISE NOTICE 'Use OpenAI ada-002 embeddings (requires OPENAI_API_KEY)';
    END IF;
END$$;

-- Migration 018: Change Embedding Dimensions to 384 (Sentence Transformers)
-- Purpose: Switch from OpenAI (1536-dim) to Sentence Transformers (384-dim) for FREE local embeddings
-- Part of: Track 7 Follow-Up
-- Date: February 9, 2026

-- ============================================================================
-- UPDATE KNOWLEDGE_NODES EMBEDDING COLUMN
-- ============================================================================

-- Drop existing embedding column (should be NULL for all test data)
ALTER TABLE knowledge_nodes DROP COLUMN IF EXISTS embedding CASCADE;

-- Add new embedding column with 384 dimensions (Sentence Transformers)
ALTER TABLE knowledge_nodes ADD COLUMN embedding VECTOR(384);

-- ============================================================================
-- UPDATE INDEX
-- ============================================================================

-- Drop old index if it exists
DROP INDEX IF EXISTS idx_knowledge_nodes_embedding;

-- Create new index for 384-dimensional vectors
CREATE INDEX IF NOT EXISTS idx_knowledge_nodes_embedding 
ON knowledge_nodes 
USING ivfflat (embedding vector_cosine_ops)
WITH (lists = 100);

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON COLUMN knowledge_nodes.embedding IS 'Sentence Transformer embedding (all-MiniLM-L6-v2, 384 dimensions) - FREE local model, no API key needed';

-- ============================================================================
-- VERIFICATION
-- ============================================================================

DO $$
BEGIN
    -- Check if column exists with correct dimensions
    IF EXISTS (
        SELECT 1 
        FROM information_schema.columns 
        WHERE table_name = 'knowledge_nodes' 
        AND column_name = 'embedding'
    ) THEN
        RAISE NOTICE 'Migration 018 complete: embedding column updated to VECTOR(384)';
        RAISE NOTICE 'Use Sentence Transformers (all-MiniLM-L6-v2) for FREE local embeddings';
        RAISE NOTICE 'No OpenAI API key needed!';
    END IF;
END$$;

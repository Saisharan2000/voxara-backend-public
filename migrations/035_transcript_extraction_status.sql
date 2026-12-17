-- Migration 035: Add extraction_status to transcripts + fix embedding dimension
-- Track 37: Knowledge Pipeline Integration
-- Date: March 28, 2026

-- ============================================================================
-- 1. ADD EXTRACTION STATUS TO TRANSCRIPTS
-- ============================================================================

ALTER TABLE transcripts
  ADD COLUMN IF NOT EXISTS extraction_status TEXT
    DEFAULT 'pending'
    CHECK (extraction_status IN ('pending', 'processing', 'complete', 'failed', 'skipped'));

ALTER TABLE transcripts
  ADD COLUMN IF NOT EXISTS extraction_completed_at TIMESTAMPTZ;

-- Index for re-processing failed extractions
CREATE INDEX IF NOT EXISTS idx_transcripts_extraction_status
  ON transcripts(extraction_status)
  WHERE extraction_status IN ('pending', 'failed');

-- ============================================================================
-- 2. FIX EMBEDDING DIMENSION MISMATCH
-- Migration 010 defined VECTOR(1536) (OpenAI ada-002) but actual embedding
-- service uses sentence-transformers (384-dim). No data exists yet so safe
-- to alter. pgvector requires matching dimensions on insert.
-- ============================================================================

-- Drop the ivfflat index first (depends on the column type)
DROP INDEX IF EXISTS idx_knowledge_nodes_embedding;

-- Change column dimension from 1536 to 384
ALTER TABLE knowledge_nodes
  ALTER COLUMN embedding TYPE VECTOR(384)
  USING embedding::VECTOR(384);

-- Recreate the ivfflat index with correct dimension
-- Note: ivfflat requires at least lists*10 rows to build. Use 10 lists for now.
CREATE INDEX IF NOT EXISTS idx_knowledge_nodes_embedding ON knowledge_nodes
    USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 10);

DO $$
BEGIN
    RAISE NOTICE 'Migration 035 complete: extraction_status added, embedding dimension fixed (1536→384)';
END $$;

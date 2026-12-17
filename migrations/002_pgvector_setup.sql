-- Migration 002: pgvector Setup
-- Purpose: Enable pgvector extension and create knowledge_chunks table for semantic search
-- Date: February 1, 2026
-- Status: Production-ready

-- ============================================================================
-- ENABLE PGVECTOR EXTENSION
-- ============================================================================
CREATE EXTENSION IF NOT EXISTS vector;

-- ============================================================================
-- KNOWLEDGE CHUNKS TABLE (with vector embeddings)
-- ============================================================================
CREATE TABLE IF NOT EXISTS knowledge_chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    transcript_id UUID REFERENCES transcripts(id) ON DELETE CASCADE,
    content TEXT NOT NULL,
    embedding VECTOR(1536), -- OpenAI ada-002 embedding dimension
    chunk_index INTEGER NOT NULL,
    word_count INTEGER NOT NULL,
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    
    CONSTRAINT knowledge_chunks_word_count_check CHECK (word_count >= 0)
);

-- Standard indexes
CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_user_id ON knowledge_chunks(user_id);
CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_transcript_id ON knowledge_chunks(transcript_id);

-- pgvector index for similarity search (IVFFlat with cosine distance)
CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_embedding ON knowledge_chunks 
    USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- ============================================================================
-- ROW-LEVEL SECURITY FOR KNOWLEDGE CHUNKS
-- ============================================================================
ALTER TABLE knowledge_chunks ENABLE ROW LEVEL SECURITY;

-- Can only access own knowledge chunks
CREATE POLICY knowledge_chunks_select_own ON knowledge_chunks
    FOR SELECT USING (user_id IN (
        SELECT id FROM users WHERE supabase_user_id = auth.uid()
    ));

CREATE POLICY knowledge_chunks_insert_own ON knowledge_chunks
    FOR INSERT WITH CHECK (user_id IN (
        SELECT id FROM users WHERE supabase_user_id = auth.uid()
    ));

-- Migration complete

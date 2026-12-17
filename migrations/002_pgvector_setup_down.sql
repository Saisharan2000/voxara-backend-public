-- Migration 002 DOWN: Rollback pgvector Setup
-- Purpose: Remove knowledge_chunks table and pgvector extension
-- Date: February 1, 2026

-- Drop RLS policies
DROP POLICY IF EXISTS knowledge_chunks_insert_own ON knowledge_chunks;
DROP POLICY IF EXISTS knowledge_chunks_select_own ON knowledge_chunks;

-- Drop table
DROP TABLE IF EXISTS knowledge_chunks CASCADE;

-- Drop extension (only if no other tables use it)
DROP EXTENSION IF EXISTS vector;

-- Rollback complete

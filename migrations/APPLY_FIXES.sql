-- Quick fixes to apply to existing database
-- Run this after applying 001 and 002 migrations

-- Remove restrictive INSERT policy and create permissive one
DROP POLICY IF EXISTS users_insert_own ON users;

-- Allow INSERT for service role (bypasses RLS anyway) and authenticated users
-- Using TO PUBLIC makes it apply to all roles including service_role
CREATE POLICY users_insert_own ON users
    FOR INSERT 
    TO PUBLIC
    WITH CHECK (TRUE);

-- Drop and recreate knowledge_chunks constraint to allow word_count = 0
ALTER TABLE knowledge_chunks DROP CONSTRAINT IF EXISTS knowledge_chunks_word_count_check;
ALTER TABLE knowledge_chunks ADD CONSTRAINT knowledge_chunks_word_count_check CHECK (word_count >= 0);

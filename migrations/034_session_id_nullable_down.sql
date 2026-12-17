-- Rollback Migration 034: Restore NOT NULL on transcripts.session_id
--
-- WARNING: This will fail if any rows have NULL session_id.
-- Before running, either:
--   1. DELETE FROM transcripts WHERE session_id IS NULL;
--   2. UPDATE transcripts SET session_id = '<placeholder-uuid>' WHERE session_id IS NULL;

-- Step 1: Backfill NULLs with a placeholder (optional — uncomment if needed)
-- UPDATE transcripts SET session_id = '00000000-0000-0000-0000-000000000000' WHERE session_id IS NULL;

-- Step 2: Restore NOT NULL constraint
ALTER TABLE transcripts ALTER COLUMN session_id SET NOT NULL;

-- Migration 059: Transcript idempotency key (client_recording_id)
-- Purpose: server-side idempotency for POST /transcripts — an optimistic-save
--          client may retry the same POST (offline queue, timeout, app kill);
--          retries must NEVER create duplicate rows, double credit deductions,
--          or double knowledge-extraction runs.
-- How: client generates a UUID per recording and sends it as
--      client_recording_id; a partial unique index on (user_id,
--      client_recording_id) makes the second INSERT fail with 23505, which the
--      router catches and answers with the EXISTING row (no credits, no
--      extraction). Rows without the field (older clients) are unaffected —
--      the partial index ignores NULLs.
-- Dependencies: transcripts table (001+), used by api/routers/transcripts.py
--   create_transcript. Deploy order: this migration MUST be applied before
--   backend code referencing the column reaches the environment.
--
-- Additive only (ALTER ADD COLUMN nullable + CREATE INDEX IF NOT EXISTS) —
-- safe on prod per the Supabase Safety Policy (additive schema changes
-- allowed). Keeps existing grants/RLS. Idempotent (IF NOT EXISTS).

ALTER TABLE transcripts
  ADD COLUMN IF NOT EXISTS client_recording_id UUID;

-- Partial unique index: one row per (user, client recording). NULLs excluded
-- so legacy clients that don't send the field can insert freely.
CREATE UNIQUE INDEX IF NOT EXISTS idx_transcripts_user_client_rec
  ON transcripts (user_id, client_recording_id)
  WHERE client_recording_id IS NOT NULL;

COMMENT ON COLUMN transcripts.client_recording_id IS
  'Client-generated idempotency key (UUID per recording). Unique per user via idx_transcripts_user_client_rec; NULL for legacy clients. Duplicate POSTs return the existing row without re-charging credits or re-running extraction.';

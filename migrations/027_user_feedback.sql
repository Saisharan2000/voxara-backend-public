-- Migration 027: user_feedback table (Phase 23.1)
--
-- Stores in-app feedback submitted through the FeedbackModal component.
-- RLS: users can only insert/read their own feedback rows.
--

CREATE TABLE IF NOT EXISTS user_feedback (
    id            UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       UUID        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    feedback_type TEXT        NOT NULL CHECK (feedback_type IN ('bug', 'feature', 'praise', 'other')),
    message       TEXT        NOT NULL CHECK (char_length(message) BETWEEN 1 AND 1000),
    context       TEXT,
    app_version   TEXT,
    plan_tier     TEXT,
    processed     BOOLEAN     NOT NULL DEFAULT FALSE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Index for admin queries (most-recent-first per user)
CREATE INDEX IF NOT EXISTS idx_user_feedback_user_id_created
    ON user_feedback (user_id, created_at DESC);

-- Index for admin processing queue (unprocessed rows, oldest-first)
CREATE INDEX IF NOT EXISTS idx_user_feedback_processed
    ON user_feedback (processed, created_at);

-- Enable Row Level Security
ALTER TABLE user_feedback ENABLE ROW LEVEL SECURITY;

-- Policy: authenticated users may only see their own rows
CREATE POLICY user_feedback_select_own
    ON user_feedback FOR SELECT
    USING (auth.uid()::text = user_id::text);

-- Policy: authenticated users may insert their own rows
CREATE POLICY user_feedback_insert_own
    ON user_feedback FOR INSERT
    WITH CHECK (auth.uid()::text = user_id::text);

-- Policy: service role bypass (used by backend with service-role key)
-- (No explicit service role policy needed — service role bypasses RLS by default in Supabase)

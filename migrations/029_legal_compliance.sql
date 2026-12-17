-- Migration 029: Legal & Compliance Foundation (Track 25)
--
-- Creates lexi_reports table for Google Play AI content policy compliance (R25.10).
-- User content-flagging endpoint (POST /lexi/report) stores rows here.
--

-- Lexi content reports (Google Play July 2025 AI content policy)
CREATE TABLE IF NOT EXISTS lexi_reports (
    id            UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       UUID         REFERENCES users(id) ON DELETE SET NULL,
    session_id    TEXT,
    message_index INT,
    reason        TEXT,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- Index for per-user report queries (admin review dashboard)
CREATE INDEX IF NOT EXISTS idx_lexi_reports_user_id
    ON lexi_reports (user_id, created_at DESC);

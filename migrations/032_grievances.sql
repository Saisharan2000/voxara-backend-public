-- Migration 032: Grievances table (Track 26 Legal Compliance)
-- Stores user-submitted grievances as required by Indian IT Rules 2021.
-- Founder: apply via Supabase SQL Editor.

CREATE TABLE IF NOT EXISTS grievances (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID        REFERENCES users(id) ON DELETE CASCADE,
    subject     TEXT        NOT NULL,
    description TEXT        NOT NULL,
    status      TEXT        NOT NULL DEFAULT 'open',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Index for founder dashboard queries (all grievances by status / user)
CREATE INDEX IF NOT EXISTS idx_grievances_user_id  ON grievances (user_id);
CREATE INDEX IF NOT EXISTS idx_grievances_status   ON grievances (status);
CREATE INDEX IF NOT EXISTS idx_grievances_created  ON grievances (created_at DESC);

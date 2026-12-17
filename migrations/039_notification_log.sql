-- Migration 039: Notification log for debugging and rate limiting
-- Track 42 Phase 42.1

CREATE TABLE IF NOT EXISTS notification_log (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id           UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    notification_type TEXT NOT NULL,
    title             TEXT NOT NULL,
    body              TEXT,
    sent_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    error             TEXT
);

CREATE INDEX IF NOT EXISTS idx_notification_log_user_type ON notification_log(user_id, notification_type);
CREATE INDEX IF NOT EXISTS idx_notification_log_sent ON notification_log(sent_at);

-- Migration 031: webhook_events table for RevenueCat webhook idempotency
-- Track 12.X Phase A — RevenueCat Billing
-- Applied: 2026-03-03

CREATE TABLE IF NOT EXISTS webhook_events (
    id             BIGSERIAL PRIMARY KEY,
    event_id       TEXT        NOT NULL UNIQUE,
    event_type     TEXT        NOT NULL,
    user_id        UUID        REFERENCES auth.users(id) ON DELETE SET NULL,
    processed_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Fast idempotency lookup
CREATE INDEX IF NOT EXISTS idx_webhook_events_event_id ON webhook_events (event_id);

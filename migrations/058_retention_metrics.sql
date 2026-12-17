-- Migration 058: Retention metrics column for analytics_daily_snapshots
-- Purpose: persist daily D1/D7/D30 retention + DAU/WAU/MAU + capture→return funnel
--          + A/B cohort breakdown as one JSONB blob, so the founder dashboard can chart
--          the retention CURVE over time (CP3 — the YC chart dependency / G6).
-- Dependencies: 023_analytics_daily_snapshots.sql, 055_last_login_at_mirror.sql
--
-- CP3 · CONTENT-FREE (docs/PRIVACY_COMPLIANCE_MATRIX.md Row 29): every value stored
--   here is a COUNT or RATE derived from BEHAVIORAL metadata only —
--   signup timestamps (users.created_at), return timestamps (users.last_login_at),
--   and usage_event TYPES (first_run_activated) — NEVER note content / transcripts /
--   Lexi queries. The funnel COUNTS that a capture happened, never what was captured.
--
-- Additive only (ALTER ADD COLUMN, NOT NULL DEFAULT '{}') — safe on prod per the
-- Supabase Safety Policy (additive schema changes allowed). Keeps existing grants.

ALTER TABLE analytics_daily_snapshots
  ADD COLUMN IF NOT EXISTS retention_metrics JSONB NOT NULL DEFAULT '{}'::jsonb;

COMMENT ON COLUMN analytics_daily_snapshots.retention_metrics IS
  'CP3 retention instrumentation (behavioral metadata only, no content — Privacy Matrix Row 29): {dau, wau, mau, retention:{d1,d7,d30:{eligible,retained,rate}}, capture_to_return:{captured,returned,rate}, cohort_breakdown}.';

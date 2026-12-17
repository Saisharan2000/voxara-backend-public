-- Track 43 Phase 3: Lexi monthly quota tracking table
-- Tracks per-user Lexi query counts by month for quota enforcement.

CREATE TABLE IF NOT EXISTS lexi_usage (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    query_count INTEGER NOT NULL DEFAULT 0,
    period      TEXT NOT NULL,  -- 'YYYY-MM' format
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(user_id, period)
);

CREATE INDEX IF NOT EXISTS idx_lexi_usage_lookup ON lexi_usage(user_id, period);

-- Atomic increment function: inserts row if missing, increments if exists.
-- Returns the new query_count after increment.
CREATE OR REPLACE FUNCTION increment_lexi_usage(p_user_id UUID, p_period TEXT)
RETURNS INTEGER
LANGUAGE plpgsql
AS $$
DECLARE
    new_count INTEGER;
BEGIN
    INSERT INTO lexi_usage (user_id, period, query_count, updated_at)
    VALUES (p_user_id, p_period, 1, now())
    ON CONFLICT (user_id, period)
    DO UPDATE SET query_count = lexi_usage.query_count + 1, updated_at = now()
    RETURNING query_count INTO new_count;
    RETURN new_count;
END;
$$;

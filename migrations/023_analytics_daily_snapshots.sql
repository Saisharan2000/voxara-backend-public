-- Migration 023: Analytics Daily Snapshots Table
-- Purpose: Store daily aggregated analytics for founder dashboard (Track 10)
-- Date: February 13, 2026
-- Dependencies: 001_initial_schema.sql (users, transcripts), 010_knowledge_nodes.sql
-- Status: Ready for production

-- ============================================================================
-- ANALYTICS DAILY SNAPSHOTS TABLE
-- ============================================================================
-- Stores pre-aggregated daily metrics to avoid expensive real-time queries
-- Updated by scheduled job at 12:05 AM UTC daily
-- ============================================================================

CREATE TABLE IF NOT EXISTS analytics_daily_snapshots (
    -- Primary key: One snapshot per day
    snapshot_date DATE PRIMARY KEY,
    
    -- ========================================================================
    -- USER METRICS
    -- ========================================================================
    total_users INTEGER NOT NULL CHECK (total_users >= 0),
    active_users_7d INTEGER NOT NULL CHECK (active_users_7d >= 0),
    active_users_30d INTEGER NOT NULL CHECK (active_users_30d >= 0),
    new_users_today INTEGER NOT NULL CHECK (new_users_today >= 0),
    
    -- ========================================================================
    -- CONTENT METRICS
    -- ========================================================================
    total_transcripts INTEGER NOT NULL CHECK (total_transcripts >= 0),
    total_knowledge_nodes INTEGER NOT NULL CHECK (total_knowledge_nodes >= 0),
    transcripts_created_today INTEGER NOT NULL CHECK (transcripts_created_today >= 0),
    knowledge_nodes_created_today INTEGER NOT NULL CHECK (knowledge_nodes_created_today >= 0),
    
    -- ========================================================================
    -- SYSTEM HEALTH METRICS
    -- ========================================================================
    total_storage_gb DECIMAL(10,2) DEFAULT 0.0 CHECK (total_storage_gb >= 0),
    api_error_rate_24h DECIMAL(5,2) DEFAULT 0.0 CHECK (api_error_rate_24h >= 0 AND api_error_rate_24h <= 100),
    avg_query_latency_ms DECIMAL(10,2) DEFAULT 0.0 CHECK (avg_query_latency_ms >= 0),
    
    -- ========================================================================
    -- METADATA
    -- ========================================================================
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================================
-- INDEXES
-- ============================================================================

-- Primary index for time-series queries (most recent first)
CREATE INDEX IF NOT EXISTS idx_analytics_snapshots_date_desc 
ON analytics_daily_snapshots(snapshot_date DESC);

-- Index for finding latest snapshot
CREATE INDEX IF NOT EXISTS idx_analytics_snapshots_created_at 
ON analytics_daily_snapshots(created_at DESC);

-- ============================================================================
-- TRIGGERS
-- ============================================================================

-- Auto-update updated_at timestamp
CREATE OR REPLACE FUNCTION update_analytics_snapshots_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER analytics_snapshots_updated_at
    BEFORE UPDATE ON analytics_daily_snapshots
    FOR EACH ROW
    EXECUTE FUNCTION update_analytics_snapshots_updated_at();

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON TABLE analytics_daily_snapshots IS 'Daily aggregated analytics metrics for founder dashboard (Track 10). Updated by cron job at 12:05 AM UTC.';

COMMENT ON COLUMN analytics_daily_snapshots.snapshot_date IS 'Date of the snapshot (UTC timezone). Primary key ensures one snapshot per day.';
COMMENT ON COLUMN analytics_daily_snapshots.total_users IS 'Total registered users (cumulative count).';
COMMENT ON COLUMN analytics_daily_snapshots.active_users_7d IS 'Users who logged in within last 7 days from snapshot_date.';
COMMENT ON COLUMN analytics_daily_snapshots.active_users_30d IS 'Users who logged in within last 30 days from snapshot_date.';
COMMENT ON COLUMN analytics_daily_snapshots.new_users_today IS 'New user registrations on snapshot_date.';
COMMENT ON COLUMN analytics_daily_snapshots.total_transcripts IS 'Total transcripts created (cumulative count).';
COMMENT ON COLUMN analytics_daily_snapshots.total_knowledge_nodes IS 'Total knowledge graph nodes (cumulative count).';
COMMENT ON COLUMN analytics_daily_snapshots.transcripts_created_today IS 'Transcripts created on snapshot_date.';
COMMENT ON COLUMN analytics_daily_snapshots.knowledge_nodes_created_today IS 'Knowledge nodes created on snapshot_date.';
COMMENT ON COLUMN analytics_daily_snapshots.total_storage_gb IS 'Total storage used in S3 (gigabytes). Queried from AWS S3 API.';
COMMENT ON COLUMN analytics_daily_snapshots.api_error_rate_24h IS 'Percentage of API requests that resulted in 5xx errors in last 24 hours.';
COMMENT ON COLUMN analytics_daily_snapshots.avg_query_latency_ms IS 'Average database query latency in milliseconds (P95).';

-- ============================================================================
-- SAMPLE DATA (for testing)
-- ============================================================================

-- Insert sample snapshot for today (will be replaced by real aggregation job)
INSERT INTO analytics_daily_snapshots (
    snapshot_date,
    total_users,
    active_users_7d,
    active_users_30d,
    new_users_today,
    total_transcripts,
    total_knowledge_nodes,
    transcripts_created_today,
    knowledge_nodes_created_today,
    total_storage_gb,
    api_error_rate_24h,
    avg_query_latency_ms
) VALUES (
    CURRENT_DATE,
    0,  -- Will be updated by aggregation job
    0,
    0,
    0,
    0,
    0,
    0,
    0,
    0.0,
    0.0,
    0.0
) ON CONFLICT (snapshot_date) DO NOTHING;

-- ============================================================================
-- VERIFICATION QUERIES
-- ============================================================================

-- Test query: Get latest snapshot
-- SELECT * FROM analytics_daily_snapshots ORDER BY snapshot_date DESC LIMIT 1;

-- Test query: Get last 30 days of snapshots
-- SELECT snapshot_date, total_users, active_users_7d 
-- FROM analytics_daily_snapshots 
-- WHERE snapshot_date >= CURRENT_DATE - INTERVAL '30 days'
-- ORDER BY snapshot_date DESC;

-- Test query: Get growth rate
-- SELECT 
--     snapshot_date,
--     total_users,
--     total_users - LAG(total_users) OVER (ORDER BY snapshot_date) AS user_growth
-- FROM analytics_daily_snapshots
-- ORDER BY snapshot_date DESC
-- LIMIT 7;

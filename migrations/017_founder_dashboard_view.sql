-- Migration 017: Founder Dashboard Materialized View
-- Purpose: Pre-aggregated metrics for founder dashboard (<20ms queries)
-- Part of: Track 7 - Database Schema Foundation
-- Date: February 8, 2026

-- ============================================================================
-- CREATE MATERIALIZED VIEW
-- ============================================================================

CREATE MATERIALIZED VIEW IF NOT EXISTS founder_dashboard_metrics AS
WITH user_metrics AS (
    SELECT 
        u.id AS user_id,
        u.email,
        u.created_at AS signup_date,
        u.last_login_at,
        
        -- Subscription info (subscription_state may not exist yet - Track 5 dependency)
        COALESCE(s.status, 'free') AS subscription_status,
        s.current_period_end AS subscription_expires_at,
        
        -- Content metrics
        COUNT(DISTINCT t.id) FILTER (WHERE t.is_deleted = FALSE) AS total_transcripts,
        COUNT(DISTINCT kn.id) FILTER (WHERE kn.is_deleted = FALSE) AS total_knowledge_nodes,
        COUNT(DISTINCT kc.id) AS total_knowledge_connections,
        
        -- Activity metrics (last 30 days)
        COUNT(DISTINCT ae.id) FILTER (
            WHERE ae.timestamp > NOW() - INTERVAL '30 days'
        ) AS events_last_30_days,
        
        MAX(t.created_at) AS last_transcript_at,
        MAX(kn.created_at) AS last_knowledge_node_at,
        
        -- Legal compliance
        u.legal_consent_version AS current_consent_version,
        u.consent_timestamp AS consent_accepted_at
        
    FROM users u
    LEFT JOIN subscriptions s ON s.user_id = u.id
    LEFT JOIN transcripts t ON t.user_id = u.id
    LEFT JOIN knowledge_nodes kn ON kn.user_id = u.id
    LEFT JOIN knowledge_connections kc ON kc.user_id = u.id
    LEFT JOIN analytics_events ae ON ae.user_id = u.id
    WHERE u.is_active = TRUE
    GROUP BY u.id, u.email, u.created_at, u.last_login_at, 
             u.legal_consent_version, u.consent_timestamp,
             s.status, s.current_period_end
),
platform_totals AS (
    SELECT
        -- Platform-wide counts
        COUNT(DISTINCT u.id) AS total_active_users,
        COUNT(DISTINCT u.id) FILTER (WHERE u.created_at > NOW() - INTERVAL '7 days') AS new_users_last_7_days,
        COUNT(DISTINCT u.id) FILTER (WHERE u.last_login_at > NOW() - INTERVAL '7 days') AS active_users_last_7_days,
        
        COUNT(DISTINCT t.id) FILTER (WHERE t.is_deleted = FALSE) AS total_transcripts,
        COUNT(DISTINCT kn.id) FILTER (WHERE kn.is_deleted = FALSE) AS total_knowledge_nodes,
        COUNT(DISTINCT kc.id) AS total_knowledge_connections,
        
        -- Storage metrics
        COUNT(DISTINCT t.id) FILTER (WHERE t.audio_url IS NOT NULL) AS total_audio_files,
        COALESCE(SUM(t.audio_duration_seconds), 0) AS total_audio_duration_seconds,
        
        -- Activity metrics
        COUNT(DISTINCT ae.id) FILTER (WHERE ae.timestamp > NOW() - INTERVAL '30 days') AS total_events_last_30_days,
        
        -- Subscription metrics
        COUNT(DISTINCT s.id) FILTER (WHERE s.status = 'active') AS active_subscriptions,
        COUNT(DISTINCT s.id) FILTER (WHERE s.status = 'trialing') AS trialing_subscriptions,
        
        -- Cost metrics (last 30 days)
        COALESCE(SUM(ct.tts_cost_cents + ct.asr_cost_cents + ct.llm_cost_cents + ct.embedding_cost_cents + ct.storage_cost_cents), 0) AS total_cost_cents_last_30_days,
        COALESCE(SUM(ct.asr_minutes), 0) AS total_asr_minutes_last_30_days,
        COALESCE(SUM(ct.llm_tokens_input + ct.llm_tokens_output), 0) AS total_llm_tokens_last_30_days
        
    FROM users u
    LEFT JOIN transcripts t ON t.user_id = u.id
    LEFT JOIN knowledge_nodes kn ON kn.user_id = u.id
    LEFT JOIN knowledge_connections kc ON kc.user_id = u.id
    LEFT JOIN analytics_events ae ON ae.user_id = u.id
    LEFT JOIN subscriptions s ON s.user_id = u.id
    LEFT JOIN cost_tracking ct ON ct.tracking_date > CURRENT_DATE - INTERVAL '30 days'
    WHERE u.is_active = TRUE
)
SELECT 
    -- Refresh metadata
    NOW() AS last_refreshed_at,
    
    -- Platform totals (single row)
    (SELECT row_to_json(platform_totals.*) FROM platform_totals) AS platform_metrics,
    
    -- Per-user metrics (aggregated as JSON array)
    json_agg(user_metrics.*) AS user_metrics
FROM user_metrics;

-- ============================================================================
-- INDEXES ON MATERIALIZED VIEW
-- ============================================================================

-- No primary key needed for single-row aggregate view

-- ============================================================================
-- REFRESH FUNCTION
-- ============================================================================

CREATE OR REPLACE FUNCTION refresh_founder_dashboard()
RETURNS void AS $$
BEGIN
    REFRESH MATERIALIZED VIEW founder_dashboard_metrics;
    RAISE NOTICE 'Founder dashboard metrics refreshed at %', NOW();
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

-- ============================================================================
-- SCHEDULE REFRESH (pg_cron - Supabase native)
-- ============================================================================

-- NOTE: pg_cron requires superuser privileges
-- Run this manually in Supabase SQL Editor after enabling pg_cron extension:

-- Enable pg_cron extension (if not already enabled)
-- CREATE EXTENSION IF NOT EXISTS pg_cron;

-- Schedule refresh every 5 minutes
-- SELECT cron.schedule(
--     'refresh-founder-dashboard',
--     '*/5 * * * *', -- Every 5 minutes
--     $$SELECT refresh_founder_dashboard();$$
-- );

-- Verify scheduled job
-- SELECT * FROM cron.job WHERE jobname = 'refresh-founder-dashboard';

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON MATERIALIZED VIEW founder_dashboard_metrics IS 
'Pre-aggregated metrics for founder dashboard. Refreshes every 5 minutes via pg_cron.
Target query time: <20ms (no joins needed).';

COMMENT ON FUNCTION refresh_founder_dashboard IS 
'Manually refresh founder dashboard metrics. Auto-runs every 5 minutes via pg_cron.';

-- ============================================================================
-- INITIAL POPULATION
-- ============================================================================

-- Populate view on first run
REFRESH MATERIALIZED VIEW founder_dashboard_metrics;

-- ============================================================================
-- VERIFICATION
-- ============================================================================

DO $$
DECLARE
    view_row_count INTEGER;
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_matviews 
        WHERE schemaname = 'public' 
        AND matviewname = 'founder_dashboard_metrics'
    ) THEN
        SELECT COUNT(*) INTO view_row_count FROM founder_dashboard_metrics;
        RAISE NOTICE 'Migration 017 complete: founder_dashboard_metrics materialized view created';
        RAISE NOTICE 'View contains % row (single aggregate)', view_row_count;
        RAISE NOTICE 'NOTE: To enable auto-refresh, run pg_cron schedule commands manually in SQL Editor';
    END IF;
END$$;

-- Migration 014: Analytics Events Table
-- Purpose: User activity events for founder dashboard
-- Part of: Track 7 - Database Schema Foundation
-- Date: February 8, 2026

-- ============================================================================
-- CREATE ANALYTICS EVENTS TABLE
-- ============================================================================

CREATE TABLE IF NOT EXISTS analytics_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    
    -- Event classification
    event_type TEXT NOT NULL, -- 'voice_recording', 'transcript_edit', 'knowledge_query', etc.
    event_category TEXT, -- 'engagement', 'conversion', 'retention'
    
    -- User context (nullable for anonymous events)
    user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    session_id UUID REFERENCES sessions(id) ON DELETE SET NULL,
    
    -- Timing
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Event metadata
    metadata JSONB DEFAULT '{}'::jsonb, -- Flexible schema for event-specific data
    
    -- Performance tracking
    duration_ms INTEGER, -- How long action took
    
    -- Constraints
    CONSTRAINT analytics_events_type_not_empty 
        CHECK (event_type != ''),
    CONSTRAINT analytics_events_duration_positive 
        CHECK (duration_ms IS NULL OR duration_ms >= 0)
);

-- ============================================================================
-- INDEXES
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_analytics_events_timestamp ON analytics_events(timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_analytics_events_user_id ON analytics_events(user_id) WHERE user_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_analytics_events_type ON analytics_events(event_type);
CREATE INDEX IF NOT EXISTS idx_analytics_events_category ON analytics_events(event_category) WHERE event_category IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_analytics_events_session ON analytics_events(session_id) WHERE session_id IS NOT NULL;

-- Composite index for user activity timeline
CREATE INDEX IF NOT EXISTS idx_analytics_events_user_time ON analytics_events(user_id, timestamp DESC) WHERE user_id IS NOT NULL;

-- ============================================================================
-- ROW LEVEL SECURITY
-- ============================================================================

ALTER TABLE analytics_events ENABLE ROW LEVEL SECURITY;

-- Users can see only their own events
DROP POLICY IF EXISTS analytics_events_user_select ON analytics_events;
CREATE POLICY analytics_events_user_select ON analytics_events
    FOR SELECT
    USING (user_id IN (SELECT id FROM users WHERE supabase_user_id = auth.uid()));

-- Admins can see all events (for founder dashboard)
DROP POLICY IF EXISTS analytics_events_admin_all ON analytics_events;
CREATE POLICY analytics_events_admin_all ON analytics_events
    FOR SELECT
    USING (
        EXISTS (
            SELECT 1 FROM users 
            WHERE users.supabase_user_id = auth.uid() 
            AND users.email = 'admin@voicenotesai.com' -- Update with actual admin check
        )
    );

-- System can insert events
DROP POLICY IF EXISTS analytics_events_system_insert ON analytics_events;
CREATE POLICY analytics_events_system_insert ON analytics_events
    FOR INSERT
    WITH CHECK (TRUE); -- Backend middleware handles validation

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON TABLE analytics_events IS 'User activity events for founder dashboard (consider partitioning by month for scale)';

COMMENT ON COLUMN analytics_events.event_type IS 
'Standard types: 
- voice_recording_started
- voice_recording_completed
- transcript_created
- transcript_edited
- knowledge_node_created
- knowledge_node_edited
- knowledge_query_submitted
- chat_message_sent
- search_performed
- upgrade_initiated
- subscription_activated';

-- ============================================================================
-- VERIFICATION
-- ============================================================================

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'analytics_events') THEN
        RAISE NOTICE 'Migration 014 complete: analytics_events table created';
    END IF;
END$$;

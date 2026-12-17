-- Migration 015: Cost Tracking Table
-- Purpose: Daily aggregated costs for founder financial dashboard
-- Part of: Track 7 - Database Schema Foundation
-- Date: February 8, 2026

-- ============================================================================
-- CREATE COST TRACKING TABLE
-- ============================================================================

CREATE TABLE IF NOT EXISTS cost_tracking (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    
    -- Time period (daily aggregation)
    tracking_date DATE NOT NULL,
    
    -- Service costs (USD cents)
    tts_cost_cents INTEGER NOT NULL DEFAULT 0, -- Text-to-speech (ElevenLabs, etc.)
    asr_cost_cents INTEGER NOT NULL DEFAULT 0, -- Speech-to-text (Deepgram)
    llm_cost_cents INTEGER NOT NULL DEFAULT 0, -- LLM API calls (OpenAI, Anthropic)
    embedding_cost_cents INTEGER NOT NULL DEFAULT 0, -- Embedding generation
    storage_cost_cents INTEGER NOT NULL DEFAULT 0, -- Audio file storage
    
    -- Usage metrics
    tts_characters INTEGER DEFAULT 0,
    asr_minutes REAL DEFAULT 0.0, -- Audio minutes transcribed
    llm_tokens_input INTEGER DEFAULT 0,
    llm_tokens_output INTEGER DEFAULT 0,
    embedding_tokens INTEGER DEFAULT 0,
    storage_gb REAL DEFAULT 0.0,
    
    -- Metadata
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Constraints
    CONSTRAINT cost_tracking_unique_date UNIQUE (tracking_date),
    CONSTRAINT cost_tracking_costs_non_negative 
        CHECK (
            tts_cost_cents >= 0 AND 
            asr_cost_cents >= 0 AND 
            llm_cost_cents >= 0 AND 
            embedding_cost_cents >= 0 AND 
            storage_cost_cents >= 0
        ),
    CONSTRAINT cost_tracking_usage_non_negative 
        CHECK (
            tts_characters >= 0 AND 
            asr_minutes >= 0 AND 
            llm_tokens_input >= 0 AND 
            llm_tokens_output >= 0 AND 
            embedding_tokens >= 0 AND 
            storage_gb >= 0
        )
);

-- ============================================================================
-- INDEXES
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_cost_tracking_date ON cost_tracking(tracking_date DESC);

-- ============================================================================
-- ROW LEVEL SECURITY
-- ============================================================================

ALTER TABLE cost_tracking ENABLE ROW LEVEL SECURITY;

-- Only admins can view cost data
DROP POLICY IF EXISTS cost_tracking_admin_select ON cost_tracking;
CREATE POLICY cost_tracking_admin_select ON cost_tracking
    FOR SELECT
    USING (
        EXISTS (
            SELECT 1 FROM users 
            WHERE users.supabase_user_id = auth.uid() 
            AND users.email = 'admin@voicenotesai.com' -- Update with actual admin check
        )
    );

-- Only system can insert/update cost data
DROP POLICY IF EXISTS cost_tracking_system_all ON cost_tracking;
CREATE POLICY cost_tracking_system_all ON cost_tracking
    FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM users 
            WHERE users.supabase_user_id = auth.uid() 
            AND users.email = 'admin@voicenotesai.com'
        )
    );

-- ============================================================================
-- HELPER FUNCTION: Increment Daily Costs
-- ============================================================================

CREATE OR REPLACE FUNCTION increment_daily_cost(
    p_date DATE,
    p_tts_cost_cents INTEGER DEFAULT 0,
    p_asr_cost_cents INTEGER DEFAULT 0,
    p_llm_cost_cents INTEGER DEFAULT 0,
    p_embedding_cost_cents INTEGER DEFAULT 0,
    p_storage_cost_cents INTEGER DEFAULT 0,
    p_tts_characters INTEGER DEFAULT 0,
    p_asr_minutes REAL DEFAULT 0.0,
    p_llm_tokens_input INTEGER DEFAULT 0,
    p_llm_tokens_output INTEGER DEFAULT 0,
    p_embedding_tokens INTEGER DEFAULT 0,
    p_storage_gb REAL DEFAULT 0.0
) RETURNS void AS $$
BEGIN
    INSERT INTO cost_tracking (
        tracking_date,
        tts_cost_cents, asr_cost_cents, llm_cost_cents, embedding_cost_cents, storage_cost_cents,
        tts_characters, asr_minutes, llm_tokens_input, llm_tokens_output, embedding_tokens, storage_gb,
        updated_at
    ) VALUES (
        p_date,
        p_tts_cost_cents, p_asr_cost_cents, p_llm_cost_cents, p_embedding_cost_cents, p_storage_cost_cents,
        p_tts_characters, p_asr_minutes, p_llm_tokens_input, p_llm_tokens_output, p_embedding_tokens, p_storage_gb,
        NOW()
    )
    ON CONFLICT (tracking_date)
    DO UPDATE SET
        tts_cost_cents = cost_tracking.tts_cost_cents + EXCLUDED.tts_cost_cents,
        asr_cost_cents = cost_tracking.asr_cost_cents + EXCLUDED.asr_cost_cents,
        llm_cost_cents = cost_tracking.llm_cost_cents + EXCLUDED.llm_cost_cents,
        embedding_cost_cents = cost_tracking.embedding_cost_cents + EXCLUDED.embedding_cost_cents,
        storage_cost_cents = cost_tracking.storage_cost_cents + EXCLUDED.storage_cost_cents,
        tts_characters = cost_tracking.tts_characters + EXCLUDED.tts_characters,
        asr_minutes = cost_tracking.asr_minutes + EXCLUDED.asr_minutes,
        llm_tokens_input = cost_tracking.llm_tokens_input + EXCLUDED.llm_tokens_input,
        llm_tokens_output = cost_tracking.llm_tokens_output + EXCLUDED.llm_tokens_output,
        embedding_tokens = cost_tracking.embedding_tokens + EXCLUDED.embedding_tokens,
        storage_gb = cost_tracking.storage_gb + EXCLUDED.storage_gb,
        updated_at = NOW();
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON TABLE cost_tracking IS 'Daily aggregated API/service costs for founder dashboard';
COMMENT ON COLUMN cost_tracking.tracking_date IS 'Date of cost aggregation (YYYY-MM-DD, unique)';
COMMENT ON COLUMN cost_tracking.tts_cost_cents IS 'Total TTS costs for the day (USD cents)';
COMMENT ON COLUMN cost_tracking.asr_cost_cents IS 'Total ASR costs for the day (USD cents)';
COMMENT ON FUNCTION increment_daily_cost IS 'Atomically increment daily costs (upsert pattern)';

-- ============================================================================
-- VERIFICATION
-- ============================================================================

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'cost_tracking') THEN
        RAISE NOTICE 'Migration 015 complete: cost_tracking table created';
    END IF;
    
    IF EXISTS (SELECT 1 FROM pg_proc WHERE proname = 'increment_daily_cost') THEN
        RAISE NOTICE 'Helper function increment_daily_cost() created';
    END IF;
END$$;

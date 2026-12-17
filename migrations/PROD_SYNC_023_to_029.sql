-- ============================================================================
-- PROD DB SYNC: Apply migrations 019–029 idempotently
-- Target project : voxara prod (eqfrzlxwhqiayawvamdy.supabase.co)
-- Date           : 2026-03-01
-- Run via        : apply_prod_sync.py  OR  Supabase Dashboard > SQL Editor
--
-- SAFETY: Every statement uses IF NOT EXISTS / CREATE OR REPLACE / DROP IF EXISTS.
--         Safe to re-run if a partial failure occurs.
-- ============================================================================


-- ============================================================
-- MIGRATION 019: Soft-delete columns — sessions + subscriptions
-- ============================================================

ALTER TABLE sessions
    ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN DEFAULT FALSE NOT NULL,
    ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP WITH TIME ZONE;

CREATE INDEX IF NOT EXISTS idx_sessions_is_deleted
    ON sessions(is_deleted) WHERE is_deleted = FALSE;

ALTER TABLE subscriptions
    ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN DEFAULT FALSE NOT NULL,
    ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP WITH TIME ZONE;

CREATE INDEX IF NOT EXISTS idx_subscriptions_is_deleted
    ON subscriptions(is_deleted) WHERE is_deleted = FALSE;


-- ============================================================
-- MIGRATION 021: Soft-delete columns — transcripts + knowledge_connections
-- ============================================================

ALTER TABLE transcripts
    ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN DEFAULT FALSE NOT NULL,
    ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP WITH TIME ZONE;

CREATE INDEX IF NOT EXISTS idx_transcripts_is_deleted
    ON transcripts(is_deleted) WHERE is_deleted = FALSE;

ALTER TABLE knowledge_connections
    ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN DEFAULT FALSE NOT NULL,
    ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW();

CREATE INDEX IF NOT EXISTS idx_knowledge_connections_is_deleted
    ON knowledge_connections(is_deleted) WHERE is_deleted = FALSE;


-- ============================================================
-- MIGRATION 022: Knowledge-agent RPC function (detect_contradictions)
-- ============================================================

CREATE OR REPLACE FUNCTION detect_contradictions(source_node_ids UUID[])
RETURNS TABLE (
    node1_id      UUID,
    node2_id      UUID,
    reasoning     TEXT,
    node1_content TEXT,
    node2_content TEXT
) AS $$
BEGIN
    RETURN QUERY
    SELECT
        kc.from_node_id AS node1_id,
        kc.to_node_id   AS node2_id,
        kc.reasoning,
        kn1.content     AS node1_content,
        kn2.content     AS node2_content
    FROM knowledge_connections kc
    JOIN knowledge_nodes kn1 ON kc.from_node_id = kn1.id
    JOIN knowledge_nodes kn2 ON kc.to_node_id   = kn2.id
    WHERE kc.connection_type = 'contradicts'
      AND kc.is_deleted  = FALSE
      AND kn1.is_deleted = FALSE
      AND kn2.is_deleted = FALSE
      AND (kc.from_node_id = ANY(source_node_ids)
           OR kc.to_node_id = ANY(source_node_ids));
END;
$$ LANGUAGE plpgsql;

COMMENT ON FUNCTION detect_contradictions IS
    'Detect contradictions between knowledge nodes for Knowledge Agent Chat (Phase 9.4)';


-- ============================================================
-- MIGRATION 023: analytics_daily_snapshots table
-- ============================================================

CREATE TABLE IF NOT EXISTS analytics_daily_snapshots (
    snapshot_date                 DATE        PRIMARY KEY,
    total_users                   INTEGER NOT NULL CHECK (total_users >= 0),
    active_users_7d               INTEGER NOT NULL CHECK (active_users_7d >= 0),
    active_users_30d              INTEGER NOT NULL CHECK (active_users_30d >= 0),
    new_users_today               INTEGER NOT NULL CHECK (new_users_today >= 0),
    total_transcripts             INTEGER NOT NULL CHECK (total_transcripts >= 0),
    total_knowledge_nodes         INTEGER NOT NULL CHECK (total_knowledge_nodes >= 0),
    transcripts_created_today     INTEGER NOT NULL CHECK (transcripts_created_today >= 0),
    knowledge_nodes_created_today INTEGER NOT NULL CHECK (knowledge_nodes_created_today >= 0),
    total_storage_gb              DECIMAL(10,2) DEFAULT 0.0 CHECK (total_storage_gb >= 0),
    api_error_rate_24h            DECIMAL(5,2)  DEFAULT 0.0 CHECK (api_error_rate_24h >= 0 AND api_error_rate_24h <= 100),
    avg_query_latency_ms          DECIMAL(10,2) DEFAULT 0.0 CHECK (avg_query_latency_ms >= 0),
    created_at                    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at                    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_analytics_snapshots_date_desc
    ON analytics_daily_snapshots(snapshot_date DESC);

CREATE INDEX IF NOT EXISTS idx_analytics_snapshots_created_at
    ON analytics_daily_snapshots(created_at DESC);

-- Auto-update updated_at on row change
CREATE OR REPLACE FUNCTION update_analytics_snapshots_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS analytics_snapshots_updated_at ON analytics_daily_snapshots;
CREATE TRIGGER analytics_snapshots_updated_at
    BEFORE UPDATE ON analytics_daily_snapshots
    FOR EACH ROW EXECUTE FUNCTION update_analytics_snapshots_updated_at();

-- Seed today's empty snapshot so dashboard doesn't 404 on first load
INSERT INTO analytics_daily_snapshots (
    snapshot_date, total_users, active_users_7d, active_users_30d,
    new_users_today, total_transcripts, total_knowledge_nodes,
    transcripts_created_today, knowledge_nodes_created_today,
    total_storage_gb, api_error_rate_24h, avg_query_latency_ms
) VALUES (
    CURRENT_DATE, 0, 0, 0, 0, 0, 0, 0, 0, 0.0, 0.0, 0.0
) ON CONFLICT (snapshot_date) DO NOTHING;


-- ============================================================
-- MIGRATION 024: Role column on users + RLS on analytics_daily_snapshots
-- ============================================================

ALTER TABLE users
    ADD COLUMN IF NOT EXISTS role VARCHAR(20) NOT NULL DEFAULT 'user'
    CHECK (role IN ('user', 'admin', 'founder'));

CREATE INDEX IF NOT EXISTS idx_users_role ON users(role);

-- Set the known founder account (idempotent – UPDATE where email matches)
UPDATE users SET role = 'founder' WHERE email = 'founder@example.com';

-- Enable RLS on analytics table
ALTER TABLE analytics_daily_snapshots ENABLE ROW LEVEL SECURITY;

-- SELECT: founders + admins only
DROP POLICY IF EXISTS analytics_founder_admin_select ON analytics_daily_snapshots;
CREATE POLICY analytics_founder_admin_select
    ON analytics_daily_snapshots FOR SELECT
    USING (
        EXISTS (
            SELECT 1 FROM users
            WHERE users.id = auth.uid()
              AND users.role IN ('founder', 'admin')
        )
    );

-- INSERT: founders + admins only (cron job)
DROP POLICY IF EXISTS analytics_founder_admin_insert ON analytics_daily_snapshots;
CREATE POLICY analytics_founder_admin_insert
    ON analytics_daily_snapshots FOR INSERT
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM users
            WHERE users.id = auth.uid()
              AND users.role IN ('founder', 'admin')
        )
    );

-- UPDATE: founders + admins only
DROP POLICY IF EXISTS analytics_founder_admin_update ON analytics_daily_snapshots;
CREATE POLICY analytics_founder_admin_update
    ON analytics_daily_snapshots FOR UPDATE
    USING (
        EXISTS (
            SELECT 1 FROM users
            WHERE users.id = auth.uid()
              AND users.role IN ('founder', 'admin')
        )
    );


-- ============================================================
-- MIGRATION 025: Analytics top-users Postgres functions
-- ============================================================

CREATE OR REPLACE FUNCTION get_top_users_by_transcripts(p_limit INTEGER DEFAULT 10)
RETURNS TABLE (
    user_id              UUID,
    email                VARCHAR,
    transcript_count     BIGINT,
    knowledge_node_count BIGINT
) AS $$
BEGIN
    RETURN QUERY
    SELECT
        u.id                        AS user_id,
        u.email,
        COUNT(DISTINCT t.id)        AS transcript_count,
        COUNT(DISTINCT kn.id)       AS knowledge_node_count
    FROM users u
    LEFT JOIN transcripts    t  ON t.user_id  = u.id
    LEFT JOIN knowledge_nodes kn ON kn.user_id = u.id
    GROUP BY u.id, u.email
    HAVING COUNT(t.id) > 0
    ORDER BY transcript_count DESC
    LIMIT p_limit;
END;
$$ LANGUAGE plpgsql STABLE;

CREATE OR REPLACE FUNCTION get_top_users_by_knowledge_nodes(p_limit INTEGER DEFAULT 10)
RETURNS TABLE (
    user_id              UUID,
    email                VARCHAR,
    transcript_count     BIGINT,
    knowledge_node_count BIGINT
) AS $$
BEGIN
    RETURN QUERY
    SELECT
        u.id                        AS user_id,
        u.email,
        COUNT(DISTINCT t.id)        AS transcript_count,
        COUNT(DISTINCT kn.id)       AS knowledge_node_count
    FROM users u
    LEFT JOIN transcripts    t  ON t.user_id  = u.id
    LEFT JOIN knowledge_nodes kn ON kn.user_id = u.id
    GROUP BY u.id, u.email
    HAVING COUNT(kn.id) > 0
    ORDER BY knowledge_node_count DESC
    LIMIT p_limit;
END;
$$ LANGUAGE plpgsql STABLE;

GRANT EXECUTE ON FUNCTION get_top_users_by_transcripts     TO service_role;
GRANT EXECUTE ON FUNCTION get_top_users_by_knowledge_nodes TO service_role;

COMMENT ON FUNCTION get_top_users_by_transcripts IS
    'Track 10 Phase 10.2: Get top N users by transcript count (optimised single query)';
COMMENT ON FUNCTION get_top_users_by_knowledge_nodes IS
    'Track 10 Phase 10.2: Get top N users by knowledge node count (optimised single query)';


-- ============================================================
-- MIGRATION 026: service_cost_rates table + seed data
-- ============================================================

CREATE TABLE IF NOT EXISTS service_cost_rates (
    service_name      TEXT PRIMARY KEY,
    cost_per_unit_usd DECIMAL(10, 8) NOT NULL,
    credits_per_unit  INTEGER        NOT NULL,
    unit_description  TEXT           NOT NULL,
    margin_pct        DECIMAL(5, 2),
    updated_at        TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    updated_by        TEXT
);

COMMENT ON TABLE service_cost_rates IS
    'Provider API cost rates and credit prices per service — Track 22 credit economics.';

INSERT INTO service_cost_rates
    (service_name, cost_per_unit_usd, credits_per_unit, unit_description, margin_pct, updated_by)
VALUES
    ('stt_streaming',   0.00009833, 12, '1 minute of audio (Deepgram Nova-3 streaming)',             51.00, 'calibration_tool_v1'),
    ('llm_query',       0.00030000,  2, '1 LLM query — document Q&A / knowledge agent (GPT-4o-mini avg)', 85.00, 'calibration_tool_v1'),
    ('voice_assistant', 0.00090000,  3, '1 voice-assistant utterance (STT + LLM + TTS bundle)',      70.00, 'calibration_tool_v1')
ON CONFLICT (service_name) DO UPDATE
    SET cost_per_unit_usd = EXCLUDED.cost_per_unit_usd,
        credits_per_unit  = EXCLUDED.credits_per_unit,
        unit_description  = EXCLUDED.unit_description,
        margin_pct        = EXCLUDED.margin_pct,
        updated_at        = NOW(),
        updated_by        = EXCLUDED.updated_by;


-- ============================================================
-- MIGRATION 027: user_feedback table + RLS
-- ============================================================

CREATE TABLE IF NOT EXISTS user_feedback (
    id            UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       UUID        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    feedback_type TEXT        NOT NULL CHECK (feedback_type IN ('bug', 'feature', 'praise', 'other')),
    message       TEXT        NOT NULL CHECK (char_length(message) BETWEEN 1 AND 1000),
    context       TEXT,
    app_version   TEXT,
    plan_tier     TEXT,
    processed     BOOLEAN     NOT NULL DEFAULT FALSE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_user_feedback_user_id_created
    ON user_feedback (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_user_feedback_processed
    ON user_feedback (processed, created_at);

ALTER TABLE user_feedback ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS user_feedback_select_own ON user_feedback;
CREATE POLICY user_feedback_select_own
    ON user_feedback FOR SELECT
    USING (auth.uid()::text = user_id::text);

DROP POLICY IF EXISTS user_feedback_insert_own ON user_feedback;
CREATE POLICY user_feedback_insert_own
    ON user_feedback FOR INSERT
    WITH CHECK (auth.uid()::text = user_id::text);


-- ============================================================
-- MIGRATION 028: Storage-limit columns
-- ============================================================

ALTER TABLE users
    ADD COLUMN IF NOT EXISTS audio_storage_bytes BIGINT NOT NULL DEFAULT 0;

ALTER TABLE transcripts
    ADD COLUMN IF NOT EXISTS audio_file_size_bytes BIGINT;

CREATE INDEX IF NOT EXISTS idx_users_audio_storage
    ON users (audio_storage_bytes)
    WHERE audio_storage_bytes > 0;


-- ============================================================
-- MIGRATION 029: lexi_reports table (Google Play AI compliance)
-- ============================================================

CREATE TABLE IF NOT EXISTS lexi_reports (
    id            UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       UUID        REFERENCES users(id) ON DELETE SET NULL,
    session_id    TEXT,
    message_index INT,
    reason        TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_lexi_reports_user_id
    ON lexi_reports (user_id, created_at DESC);


-- ============================================================
-- APPLY_FIXES: Permissive users INSERT policy + knowledge_chunks constraint fix
-- ============================================================

-- Replace any overly-restrictive INSERT policy on users
DROP POLICY IF EXISTS users_insert_own ON users;
CREATE POLICY users_insert_own ON users
    FOR INSERT TO PUBLIC
    WITH CHECK (TRUE);

-- Allow word_count = 0 (was mistakenly > 0 in some environments)
ALTER TABLE knowledge_chunks
    DROP CONSTRAINT IF EXISTS knowledge_chunks_word_count_check;
ALTER TABLE knowledge_chunks
    ADD CONSTRAINT knowledge_chunks_word_count_check CHECK (word_count >= 0);


-- ============================================================
-- VERIFICATION (run manually after applying to confirm success)
-- ============================================================
-- SELECT table_name FROM information_schema.tables
--   WHERE table_schema = 'public' ORDER BY table_name;
--
-- Expected new tables: analytics_daily_snapshots, lexi_reports,
--                      service_cost_rates, user_feedback
--
-- SELECT email, role FROM users WHERE email = 'founder@example.com';
-- Expected: role = 'founder'

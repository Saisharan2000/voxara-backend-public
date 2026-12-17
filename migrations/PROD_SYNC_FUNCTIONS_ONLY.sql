-- PROD_SYNC_FUNCTIONS_ONLY.sql
-- Re-apply ONLY the PL/pgSQL functions that failed due to the $$ splitter bug.
-- Safe to re-run (CREATE OR REPLACE).

-- ── Migration 022: detect_contradictions ────────────────────────────────────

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

-- ── Migration 023: update_analytics_snapshots_updated_at trigger function ───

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

-- ── Migration 025: get_top_users_by_transcripts ──────────────────────────────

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
    LEFT JOIN transcripts     t  ON t.user_id  = u.id
    LEFT JOIN knowledge_nodes kn ON kn.user_id = u.id
    GROUP BY u.id, u.email
    HAVING COUNT(t.id) > 0
    ORDER BY transcript_count DESC
    LIMIT p_limit;
END;
$$ LANGUAGE plpgsql STABLE;

-- ── Migration 025: get_top_users_by_knowledge_nodes ──────────────────────────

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
    LEFT JOIN transcripts     t  ON t.user_id  = u.id
    LEFT JOIN knowledge_nodes kn ON kn.user_id = u.id
    GROUP BY u.id, u.email
    HAVING COUNT(kn.id) > 0
    ORDER BY knowledge_node_count DESC
    LIMIT p_limit;
END;
$$ LANGUAGE plpgsql STABLE;

GRANT EXECUTE ON FUNCTION get_top_users_by_transcripts     TO service_role;
GRANT EXECUTE ON FUNCTION get_top_users_by_knowledge_nodes TO service_role;

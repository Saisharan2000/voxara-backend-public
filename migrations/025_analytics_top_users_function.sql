-- Migration 025: Create Postgres function for efficient top-users queries
-- Track 10 Phase 10.2 - Performance optimization
-- Created: 2026-02-14

-- ============================================================================
-- Function: get_top_users_by_transcripts
-- ============================================================================
-- Efficiently retrieves top N users ranked by transcript count
-- Uses a single aggregated query instead of N+1 queries

CREATE OR REPLACE FUNCTION get_top_users_by_transcripts(p_limit INTEGER DEFAULT 10)
RETURNS TABLE (
    user_id UUID,
    email VARCHAR,
    transcript_count BIGINT,
    knowledge_node_count BIGINT
) AS $$
BEGIN
    RETURN QUERY
    SELECT 
        u.id as user_id,
        u.email,
        COUNT(DISTINCT t.id) as transcript_count,
        COUNT(DISTINCT kn.id) as knowledge_node_count
    FROM users u
    LEFT JOIN transcripts t ON t.user_id = u.id
    LEFT JOIN knowledge_nodes kn ON kn.user_id = u.id
    GROUP BY u.id, u.email
    HAVING COUNT(t.id) > 0
    ORDER BY transcript_count DESC
    LIMIT p_limit;
END;
$$ LANGUAGE plpgsql STABLE;

-- ============================================================================
-- Function: get_top_users_by_knowledge_nodes
-- ============================================================================
-- Efficiently retrieves top N users ranked by knowledge node count
-- Uses a single aggregated query instead of N+1 queries

CREATE OR REPLACE FUNCTION get_top_users_by_knowledge_nodes(p_limit INTEGER DEFAULT 10)
RETURNS TABLE (
    user_id UUID,
    email VARCHAR,
    transcript_count BIGINT,
    knowledge_node_count BIGINT
) AS $$
BEGIN
    RETURN QUERY
    SELECT 
        u.id as user_id,
        u.email,
        COUNT(DISTINCT t.id) as transcript_count,
        COUNT(DISTINCT kn.id) as knowledge_node_count
    FROM users u
    LEFT JOIN transcripts t ON t.user_id = u.id
    LEFT JOIN knowledge_nodes kn ON kn.user_id = u.id
    GROUP BY u.id, u.email
    HAVING COUNT(kn.id) > 0
    ORDER BY knowledge_node_count DESC
    LIMIT p_limit;
END;
$$ LANGUAGE plpgsql STABLE;

-- ============================================================================
-- Grant Permissions
-- ============================================================================
-- Grant execute permission to service role for analytics API

GRANT EXECUTE ON FUNCTION get_top_users_by_transcripts TO service_role;
GRANT EXECUTE ON FUNCTION get_top_users_by_knowledge_nodes TO service_role;

-- ============================================================================
-- Comments
-- ============================================================================

COMMENT ON FUNCTION get_top_users_by_transcripts IS 'Track 10 Phase 10.2: Get top N users by transcript count (optimized single query)';
COMMENT ON FUNCTION get_top_users_by_knowledge_nodes IS 'Track 10 Phase 10.2: Get top N users by knowledge node count (optimized single query)';

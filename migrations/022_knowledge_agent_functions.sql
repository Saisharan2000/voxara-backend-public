-- Migration 022: Knowledge Agent Support Functions
-- Purpose: RPC functions for Phase 9.4 - Knowledge Agent Chat
-- Date: February 12, 2026

-- ============================================================================
-- CONTRADICTION DETECTION FUNCTION
-- ============================================================================

CREATE OR REPLACE FUNCTION detect_contradictions(source_node_ids UUID[])
RETURNS TABLE (
    node1_id UUID,
    node2_id UUID,
    reasoning TEXT,
    node1_content TEXT,
    node2_content TEXT
) AS $$
BEGIN
    -- Find all contradictions where either node is in source list
    RETURN QUERY
    SELECT 
        kc.from_node_id AS node1_id,
        kc.to_node_id AS node2_id,
        kc.reasoning,
        kn1.content AS node1_content,
        kn2.content AS node2_content
    FROM knowledge_connections kc
    JOIN knowledge_nodes kn1 ON kc.from_node_id = kn1.id
    JOIN knowledge_nodes kn2 ON kc.to_node_id = kn2.id
    WHERE kc.connection_type = 'contradicts'
      AND kc.is_deleted = FALSE
      AND kn1.is_deleted = FALSE
      AND kn2.is_deleted = FALSE
      AND (kc.from_node_id = ANY(source_node_ids) OR kc.to_node_id = ANY(source_node_ids));
END;
$$ LANGUAGE plpgsql;

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON FUNCTION detect_contradictions IS 
'Detect contradictions between knowledge nodes for Knowledge Agent Chat (Phase 9.4)';

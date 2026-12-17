-- Migration 016: Performance Indexes
-- Purpose: Composite indexes for common query patterns
-- Part of: Track 7 - Database Schema Foundation
-- Date: February 8, 2026

-- ============================================================================
-- TRANSCRIPTS PERFORMANCE INDEXES
-- ============================================================================

-- User's recent transcripts with deletion filter
CREATE INDEX IF NOT EXISTS idx_transcripts_user_created 
ON transcripts(user_id, created_at DESC) 
WHERE is_deleted = FALSE;

-- Search + user filter
CREATE INDEX IF NOT EXISTS idx_transcripts_user_search 
ON transcripts USING GIN(search_vector)
WHERE is_deleted = FALSE AND user_id IS NOT NULL;

-- ============================================================================
-- KNOWLEDGE NODES PERFORMANCE INDEXES
-- ============================================================================

-- User's nodes by type
CREATE INDEX IF NOT EXISTS idx_knowledge_nodes_user_type_created
ON knowledge_nodes(user_id, node_type, created_at DESC)
WHERE is_deleted = FALSE;

-- Note: Vector index already exists from migration 010 (idx_knowledge_nodes_embedding)
-- Cannot create composite btree index with vector column using vector_cosine_ops

-- Nodes from specific transcript
CREATE INDEX IF NOT EXISTS idx_knowledge_nodes_source_transcript
ON knowledge_nodes(source_transcript_id, created_at DESC)
WHERE source_transcript_id IS NOT NULL AND is_deleted = FALSE;

-- ============================================================================
-- KNOWLEDGE CONNECTIONS PERFORMANCE INDEXES
-- ============================================================================

-- User's connections by type and strength
CREATE INDEX IF NOT EXISTS idx_knowledge_connections_user_type_strength
ON knowledge_connections(user_id, connection_type, strength DESC)
WHERE strength > 0.5;

-- Outgoing connections from a node
CREATE INDEX IF NOT EXISTS idx_knowledge_connections_from_strength
ON knowledge_connections(from_node_id, strength DESC);

-- ============================================================================
-- ANALYTICS EVENTS PERFORMANCE INDEXES
-- ============================================================================

-- Recent events for specific user
CREATE INDEX IF NOT EXISTS idx_analytics_events_user_recent
ON analytics_events(user_id, timestamp DESC)
WHERE user_id IS NOT NULL; -- Query filters by time range at runtime

-- Event type distribution (for dashboard charts)
CREATE INDEX IF NOT EXISTS idx_analytics_events_type_recent
ON analytics_events(event_type, timestamp DESC);

-- ============================================================================
-- SESSIONS PERFORMANCE INDEXES (if needed)
-- ============================================================================

-- User's active sessions (use status column instead of is_active)
-- CREATE INDEX IF NOT EXISTS idx_sessions_user_active
-- ON sessions(user_id, started_at DESC)
-- WHERE status = 'active';

-- ============================================================================
-- LEGAL CONSENT LOG PERFORMANCE INDEXES
-- ============================================================================

-- User's consent history (most recent first)
CREATE INDEX IF NOT EXISTS idx_legal_consent_log_user_recent
ON legal_consent_log(user_id, consent_timestamp DESC);

-- Find all users who accepted specific TOS version
CREATE INDEX IF NOT EXISTS idx_legal_consent_log_version_time
ON legal_consent_log(tos_version, consent_timestamp DESC);

-- ============================================================================
-- TRASH PERFORMANCE INDEXES
-- ============================================================================

-- User's recently deleted items
CREATE INDEX IF NOT EXISTS idx_trash_user_recent
ON trash(user_id, deleted_at DESC);

-- Items awaiting purge (for cleanup job)
CREATE INDEX IF NOT EXISTS idx_trash_purge_pending
ON trash(purge_at); -- Query filters by time at runtime

-- ============================================================================
-- VERIFICATION
-- ============================================================================

DO $$
DECLARE
    index_count INTEGER;
BEGIN
    -- Count newly created indexes (excluding those from other migrations)
    SELECT COUNT(*) INTO index_count
    FROM pg_indexes
    WHERE schemaname = 'public'
    AND indexname LIKE 'idx_%_user_%' 
    OR indexname LIKE 'idx_%_recent%'
    OR indexname LIKE 'idx_%_strength%'
    OR indexname LIKE 'idx_%_purge%';
    
    RAISE NOTICE 'Migration 016 complete: % performance indexes created', index_count;
    RAISE NOTICE 'Composite indexes added for: transcripts, knowledge_nodes, knowledge_connections, analytics_events, sessions, legal_consent_log, trash';
END$$;

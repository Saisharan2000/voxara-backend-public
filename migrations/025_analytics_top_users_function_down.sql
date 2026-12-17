-- Migration 025 Down: Drop top-users functions
-- Track 10 Phase 10.2 - Rollback

DROP FUNCTION IF EXISTS get_top_users_by_transcripts(INTEGER);
DROP FUNCTION IF EXISTS get_top_users_by_knowledge_nodes(INTEGER);

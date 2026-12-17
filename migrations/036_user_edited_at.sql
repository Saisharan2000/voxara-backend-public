-- Migration 036: Add user_edited_at for legal audit trail
-- Purpose: Track when users explicitly edit their content (distinct from system updates)
-- Date: March 31, 2026

ALTER TABLE transcripts
  ADD COLUMN IF NOT EXISTS user_edited_at TIMESTAMPTZ DEFAULT NULL;

ALTER TABLE knowledge_nodes
  ADD COLUMN IF NOT EXISTS user_edited_at TIMESTAMPTZ DEFAULT NULL;

-- Populate user_edited_at for transcripts that have been edited (edited_text differs from raw_text)
UPDATE transcripts
  SET user_edited_at = updated_at
  WHERE edited_text IS NOT NULL AND edited_text != raw_text AND user_edited_at IS NULL;

COMMENT ON COLUMN transcripts.user_edited_at IS 'Timestamp of last user edit (NULL = never edited by user)';
COMMENT ON COLUMN knowledge_nodes.user_edited_at IS 'Timestamp of last user edit (NULL = never edited by user)';

-- ============================================================================
-- VERIFICATION
-- ============================================================================

DO $$
DECLARE
    col_count INTEGER;
BEGIN
    SELECT COUNT(*) INTO col_count
    FROM information_schema.columns
    WHERE table_name IN ('transcripts', 'knowledge_nodes')
    AND column_name = 'user_edited_at';

    RAISE NOTICE 'Migration 036 complete: % user_edited_at columns added', col_count;
END$$;

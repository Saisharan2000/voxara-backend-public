-- Migration 019: Add Soft-Delete Columns
-- Purpose: Add is_deleted and deleted_at columns to sessions and subscriptions tables
-- Part of: Track 8 Phase 8.1 - Soft-Delete Enforcement
-- Date: February 9, 2026

-- ============================================================================
-- UPDATE SESSIONS TABLE
-- ============================================================================

-- Add soft-delete columns to sessions table
ALTER TABLE sessions 
ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN DEFAULT FALSE NOT NULL,
ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP WITH TIME ZONE;

-- Add comment for clarity
COMMENT ON COLUMN sessions.is_deleted IS 'Soft-delete flag - TRUE when session is deleted but recoverable from trash';
COMMENT ON COLUMN sessions.deleted_at IS 'Timestamp when session was soft-deleted';

-- Add index for efficient filtering of non-deleted sessions
CREATE INDEX IF NOT EXISTS idx_sessions_is_deleted ON sessions(is_deleted) WHERE is_deleted = FALSE;

-- ============================================================================
-- UPDATE SUBSCRIPTIONS TABLE
-- ============================================================================

-- Add soft-delete columns to subscriptions table
ALTER TABLE subscriptions 
ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN DEFAULT FALSE NOT NULL,
ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP WITH TIME ZONE;

-- Add comment for clarity
COMMENT ON COLUMN subscriptions.is_deleted IS 'Soft-delete flag - TRUE when subscription is deleted but retained for audit trail (billing disputes)';
COMMENT ON COLUMN subscriptions.deleted_at IS 'Timestamp when subscription was soft-deleted';

-- Add index for efficient filtering of non-deleted subscriptions
CREATE INDEX IF NOT EXISTS idx_subscriptions_is_deleted ON subscriptions(is_deleted) WHERE is_deleted = FALSE;

-- ============================================================================
-- VERIFICATION
-- ============================================================================

-- Verify columns were added
DO $$
BEGIN
    -- Check sessions.is_deleted exists
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns 
        WHERE table_name = 'sessions' 
        AND column_name = 'is_deleted'
    ) THEN
        RAISE EXCEPTION 'Migration 019 failed: sessions.is_deleted column not found';
    END IF;
    
    -- Check sessions.deleted_at exists
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns 
        WHERE table_name = 'sessions' 
        AND column_name = 'deleted_at'
    ) THEN
        RAISE EXCEPTION 'Migration 019 failed: sessions.deleted_at column not found';
    END IF;
    
    -- Check subscriptions.is_deleted exists
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns 
        WHERE table_name = 'subscriptions' 
        AND column_name = 'is_deleted'
    ) THEN
        RAISE EXCEPTION 'Migration 019 failed: subscriptions.is_deleted column not found';
    END IF;
    
    -- Check subscriptions.deleted_at exists
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns 
        WHERE table_name = 'subscriptions' 
        AND column_name = 'deleted_at'
    ) THEN
        RAISE EXCEPTION 'Migration 019 failed: subscriptions.deleted_at column not found';
    END IF;
    
    RAISE NOTICE 'Migration 019 completed successfully!';
    RAISE NOTICE '  - sessions.is_deleted: ✓';
    RAISE NOTICE '  - sessions.deleted_at: ✓';
    RAISE NOTICE '  - subscriptions.is_deleted: ✓';
    RAISE NOTICE '  - subscriptions.deleted_at: ✓';
END $$;

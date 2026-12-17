-- Migration 019 Rollback: Remove Soft-Delete Columns
-- Purpose: Rollback soft-delete columns from sessions and subscriptions tables
-- Part of: Track 8 Phase 8.1 - Soft-Delete Enforcement
-- Date: February 9, 2026

-- ============================================================================
-- ROLLBACK SESSIONS TABLE
-- ============================================================================

-- Drop indexes first
DROP INDEX IF EXISTS idx_sessions_is_deleted;

-- Drop soft-delete columns from sessions
ALTER TABLE sessions 
DROP COLUMN IF EXISTS is_deleted,
DROP COLUMN IF EXISTS deleted_at;

-- ============================================================================
-- ROLLBACK SUBSCRIPTIONS TABLE
-- ============================================================================

-- Drop indexes first
DROP INDEX IF EXISTS idx_subscriptions_is_deleted;

-- Drop soft-delete columns from subscriptions
ALTER TABLE subscriptions 
DROP COLUMN IF EXISTS is_deleted,
DROP COLUMN IF EXISTS deleted_at;

-- ============================================================================
-- VERIFICATION
-- ============================================================================

-- Verify columns were removed
DO $$
BEGIN
    -- Check sessions.is_deleted removed
    IF EXISTS (
        SELECT 1 FROM information_schema.columns 
        WHERE table_name = 'sessions' 
        AND column_name = 'is_deleted'
    ) THEN
        RAISE EXCEPTION 'Migration 019 rollback failed: sessions.is_deleted still exists';
    END IF;
    
    -- Check subscriptions.is_deleted removed
    IF EXISTS (
        SELECT 1 FROM information_schema.columns 
        WHERE table_name = 'subscriptions' 
        AND column_name = 'is_deleted'
    ) THEN
        RAISE EXCEPTION 'Migration 019 rollback failed: subscriptions.is_deleted still exists';
    END IF;
    
    RAISE NOTICE 'Migration 019 rollback completed successfully!';
END $$;

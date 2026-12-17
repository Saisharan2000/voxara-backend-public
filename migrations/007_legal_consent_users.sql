-- Migration 007: Legal Consent Tracking - Users Table Extension
-- Purpose: Add legal consent fields to users table for ToS tracking
-- Part of: Track 7 - Database Schema Foundation
-- Date: February 8, 2026

-- ============================================================================
-- ADD LEGAL CONSENT COLUMNS TO USERS TABLE
-- ============================================================================

-- Add consent tracking columns
ALTER TABLE users 
ADD COLUMN IF NOT EXISTS legal_consent_version TEXT,
ADD COLUMN IF NOT EXISTS consent_timestamp TIMESTAMPTZ,
ADD COLUMN IF NOT EXISTS consent_ip_address TEXT,
ADD COLUMN IF NOT EXISTS consent_user_agent TEXT;

-- Add constraints
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint 
        WHERE conname = 'users_consent_version_check'
    ) THEN
        ALTER TABLE users 
        ADD CONSTRAINT users_consent_version_check 
            CHECK (legal_consent_version IS NULL OR legal_consent_version != '');
    END IF;
END$$;

-- Add comments for documentation
COMMENT ON COLUMN users.legal_consent_version IS 'ToS version accepted (e.g., "v1.0", "v2.0")';
COMMENT ON COLUMN users.consent_timestamp IS 'UTC timestamp when user accepted ToS';
COMMENT ON COLUMN users.consent_ip_address IS 'IP address during ToS acceptance';
COMMENT ON COLUMN users.consent_user_agent IS 'Browser/device fingerprint during signup';

-- Create index for ToS version queries (find users on old ToS)
CREATE INDEX IF NOT EXISTS idx_users_consent_version ON users(legal_consent_version);

-- ============================================================================
-- VERIFICATION QUERY
-- ============================================================================

-- Verify columns were added
DO $$
DECLARE
    col_count INTEGER;
BEGIN
    SELECT COUNT(*) INTO col_count
    FROM information_schema.columns
    WHERE table_name = 'users'
    AND column_name IN ('legal_consent_version', 'consent_timestamp', 'consent_ip_address', 'consent_user_agent');
    
    RAISE NOTICE 'Migration 007 complete: % consent columns added to users table', col_count;
END$$;

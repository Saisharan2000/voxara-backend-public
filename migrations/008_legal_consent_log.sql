-- Migration 008: Legal Consent Log Table
-- Purpose: Immutable audit log of all ToS acceptances
-- Part of: Track 7 - Database Schema Foundation  
-- Date: February 8, 2026

-- ============================================================================
-- CREATE LEGAL CONSENT LOG TABLE
-- ============================================================================

CREATE TABLE IF NOT EXISTS legal_consent_log (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    tos_version TEXT NOT NULL,
    consent_timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ip_address TEXT,
    user_agent TEXT,
    device_fingerprint TEXT,
    consent_method TEXT DEFAULT 'signup', -- 'signup', 're-acceptance', 'admin-force'
    metadata JSONB DEFAULT '{}'::jsonb,
    
    CONSTRAINT legal_consent_log_tos_version_check 
        CHECK (tos_version != ''),
    CONSTRAINT legal_consent_log_consent_method_check
        CHECK (consent_method IN ('signup', 're-acceptance', 'admin-force'))
);

-- ============================================================================
-- INDEXES
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_legal_consent_log_user_id ON legal_consent_log(user_id);
CREATE INDEX IF NOT EXISTS idx_legal_consent_log_tos_version ON legal_consent_log(tos_version);
CREATE INDEX IF NOT EXISTS idx_legal_consent_log_timestamp ON legal_consent_log(consent_timestamp DESC);

-- ============================================================================
-- ROW LEVEL SECURITY
-- ============================================================================

ALTER TABLE legal_consent_log ENABLE ROW LEVEL SECURITY;

-- Users can see their own consent log
DROP POLICY IF EXISTS legal_consent_log_user_select ON legal_consent_log;
CREATE POLICY legal_consent_log_user_select ON legal_consent_log
    FOR SELECT
    USING (user_id IN (
        SELECT id FROM users WHERE supabase_user_id = auth.uid()
    ));

-- Admins/support can see all
DROP POLICY IF EXISTS legal_consent_log_admin_all ON legal_consent_log;
CREATE POLICY legal_consent_log_admin_all ON legal_consent_log
    FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM users 
            WHERE users.supabase_user_id = auth.uid() 
            AND users.email = 'admin@voicenotesai.com' -- Update with actual admin check
        )
    );

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON TABLE legal_consent_log IS 'Immutable audit log of all ToS acceptances';
COMMENT ON COLUMN legal_consent_log.consent_method IS 'How consent was given: signup, re-acceptance, admin-force';
COMMENT ON COLUMN legal_consent_log.device_fingerprint IS 'Optional browser fingerprint for fraud detection';

-- ============================================================================
-- VERIFICATION
-- ============================================================================

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'legal_consent_log') THEN
        RAISE NOTICE 'Migration 008 complete: legal_consent_log table created';
    END IF;
END$$;

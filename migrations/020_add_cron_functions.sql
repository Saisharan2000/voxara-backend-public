-- Migration 020: Add Cron Functions for Trash Cleanup & IP Anonymization
-- Part of Track 8 Phase 8.3 - Legal Compliance & Data Integrity
-- 
-- This migration creates:
-- 1. Function to purge old trash entries (>30 days)
-- 2. Function to anonymize old IP addresses (>90 days) to /16 subnet
-- 3. pg_cron jobs to run these functions daily

-- ============================================================================
-- FUNCTION 1: Purge Old Trash Entries
-- ============================================================================

CREATE OR REPLACE FUNCTION purge_old_trash_entries()
RETURNS TABLE (
    deleted_count INTEGER,
    execution_timestamp TIMESTAMPTZ
) AS $$
DECLARE
    v_deleted_count INTEGER;
    v_grace_period_days INTEGER := 30;
BEGIN
    -- Delete trash entries older than grace period
    DELETE FROM trash
    WHERE deleted_at < NOW() - INTERVAL '1 day' * v_grace_period_days;
    
    GET DIAGNOSTICS v_deleted_count = ROW_COUNT;
    
    -- Log execution
    RAISE NOTICE 'Purged % trash entries older than % days', v_deleted_count, v_grace_period_days;
    
    -- Return results
    RETURN QUERY SELECT v_deleted_count, NOW();
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

COMMENT ON FUNCTION purge_old_trash_entries() IS 
'Deletes trash entries older than 30 days (GDPR grace period). Returns count of deleted entries.';


-- ============================================================================
-- FUNCTION 2: Anonymize Old IP Addresses
-- ============================================================================

CREATE OR REPLACE FUNCTION anonymize_old_ip_addresses()
RETURNS TABLE (
    anonymized_count INTEGER,
    execution_timestamp TIMESTAMPTZ
) AS $$
DECLARE
    v_consent_log_count INTEGER;
    v_users_count INTEGER;
    v_total_count INTEGER;
    v_retention_days INTEGER := 90;
BEGIN
    -- Anonymize IP addresses in legal_consent_log older than retention period
    -- Converts IP to /16 subnet (e.g., 192.168.1.1 → 192.168.0.0)
    UPDATE legal_consent_log
    SET 
        ip_address = CASE
            -- IPv4: Keep first two octets, zero out last two
            WHEN ip_address ~ '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$' THEN
                REGEXP_REPLACE(ip_address, '^([0-9]+\.[0-9]+)\.[0-9]+\.[0-9]+$', '\1.0.0')
            -- IPv6: Keep first 4 groups (64 bits), zero out rest
            -- NOTE: char class must NOT include ':' — otherwise greedy match spans
            -- multiple groups and leaves partial interface-ID bits (GDPR gap).
            WHEN ip_address ~ ':' THEN
                REGEXP_REPLACE(ip_address, '^([0-9a-f]+:[0-9a-f]+:[0-9a-f]+:[0-9a-f]+):.*$', '\1::')
            -- Unknown format: Replace with placeholder
            ELSE '0.0.0.0'
        END,
        metadata = JSONB_SET(
            COALESCE(metadata, '{}'::JSONB),
            '{ip_anonymized}',
            'true'::JSONB
        )
    WHERE 
        consent_timestamp < NOW() - INTERVAL '1 day' * v_retention_days
        AND (metadata->>'ip_anonymized' IS NULL OR metadata->>'ip_anonymized' = 'false');
    
    GET DIAGNOSTICS v_consent_log_count = ROW_COUNT;
    
    -- Also anonymize IPs in users table (consent_ip_address)
    UPDATE users
    SET 
        consent_ip_address = CASE
            WHEN consent_ip_address ~ '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$' THEN
                REGEXP_REPLACE(consent_ip_address, '^([0-9]+\.[0-9]+)\.[0-9]+\.[0-9]+$', '\1.0.0')
            WHEN consent_ip_address ~ ':' THEN
                REGEXP_REPLACE(consent_ip_address, '^([0-9a-f]+:[0-9a-f]+:[0-9a-f]+:[0-9a-f]+):.*$', '\1::')
            ELSE '0.0.0.0'
        END
    WHERE 
        consent_timestamp < NOW() - INTERVAL '1 day' * v_retention_days
        AND consent_ip_address IS NOT NULL
        AND consent_ip_address NOT LIKE '%.0.0';  -- Skip already anonymized
    
    GET DIAGNOSTICS v_users_count = ROW_COUNT;
    
    -- Calculate total count
    v_total_count := v_consent_log_count + v_users_count;
    
    -- Log execution
    RAISE NOTICE 'Anonymized % IP addresses (% from legal_consent_log, % from users) older than % days', 
        v_total_count, v_consent_log_count, v_users_count, v_retention_days;
    
    -- Return results
    RETURN QUERY SELECT v_total_count, NOW();
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

COMMENT ON FUNCTION anonymize_old_ip_addresses() IS 
'Anonymizes IP addresses older than 90 days to /16 subnet for GDPR compliance. Returns count of anonymized entries.';


-- ============================================================================
-- SCHEDULE CRON JOBS
-- ============================================================================

-- Note: pg_cron extension must be enabled first
-- SELECT cron.schedule('job_name', 'cron_schedule', 'SQL_command');

-- Job 1: Purge old trash entries daily at 2 AM UTC
SELECT cron.schedule(
    'purge_old_trash',
    '0 2 * * *',  -- Every day at 2:00 AM UTC
    'SELECT purge_old_trash_entries();'
);

-- Job 2: Anonymize old IP addresses daily at 3 AM UTC
SELECT cron.schedule(
    'anonymize_old_ips',
    '0 3 * * *',  -- Every day at 3:00 AM UTC
    'SELECT anonymize_old_ip_addresses();'
);


-- ============================================================================
-- VERIFICATION
-- ============================================================================

DO $$
BEGIN
    -- Verify functions exist
    IF NOT EXISTS (
        SELECT 1 FROM pg_proc WHERE proname = 'purge_old_trash_entries'
    ) THEN
        RAISE EXCEPTION 'Function purge_old_trash_entries not found';
    END IF;
    
    IF NOT EXISTS (
        SELECT 1 FROM pg_proc WHERE proname = 'anonymize_old_ip_addresses'
    ) THEN
        RAISE EXCEPTION 'Function anonymize_old_ip_addresses not found';
    END IF;
    
    -- Verify cron jobs scheduled
    IF NOT EXISTS (
        SELECT 1 FROM cron.job WHERE jobname = 'purge_old_trash'
    ) THEN
        RAISE NOTICE 'Warning: Cron job purge_old_trash not scheduled (pg_cron may not be enabled)';
    END IF;
    
    IF NOT EXISTS (
        SELECT 1 FROM cron.job WHERE jobname = 'anonymize_old_ips'
    ) THEN
        RAISE NOTICE 'Warning: Cron job anonymize_old_ips not scheduled (pg_cron may not be enabled)';
    END IF;
    
    RAISE NOTICE 'Migration 020 completed successfully';
END $$;

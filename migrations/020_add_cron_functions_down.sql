-- Rollback Migration 020: Remove Cron Functions and Jobs
-- Part of Track 8 Phase 8.3 - Legal Compliance & Data Integrity

-- ============================================================================
-- UNSCHEDULE CRON JOBS
-- ============================================================================

-- Remove cron jobs (ignore errors if pg_cron not enabled)
DO $$
BEGIN
    -- Unschedule trash purge job
    PERFORM cron.unschedule('purge_old_trash');
EXCEPTION
    WHEN undefined_table THEN
        RAISE NOTICE 'pg_cron not available, skipping job removal';
    WHEN OTHERS THEN
        RAISE NOTICE 'Error removing cron job purge_old_trash: %', SQLERRM;
END $$;

DO $$
BEGIN
    -- Unschedule IP anonymization job
    PERFORM cron.unschedule('anonymize_old_ips');
EXCEPTION
    WHEN undefined_table THEN
        RAISE NOTICE 'pg_cron not available, skipping job removal';
    WHEN OTHERS THEN
        RAISE NOTICE 'Error removing cron job anonymize_old_ips: %', SQLERRM;
END $$;


-- ============================================================================
-- DROP FUNCTIONS
-- ============================================================================

DROP FUNCTION IF EXISTS anonymize_old_ip_addresses();
DROP FUNCTION IF EXISTS purge_old_trash_entries();


-- ============================================================================
-- VERIFICATION
-- ============================================================================

DO $$
BEGIN
    -- Verify functions removed
    IF EXISTS (
        SELECT 1 FROM pg_proc WHERE proname = 'purge_old_trash_entries'
    ) THEN
        RAISE EXCEPTION 'Function purge_old_trash_entries still exists';
    END IF;
    
    IF EXISTS (
        SELECT 1 FROM pg_proc WHERE proname = 'anonymize_old_ip_addresses'
    ) THEN
        RAISE EXCEPTION 'Function anonymize_old_ip_addresses still exists';
    END IF;
    
    RAISE NOTICE 'Rollback Migration 020 completed successfully';
END $$;

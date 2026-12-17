-- ============================================================================
-- Migration 030 DOWN: Restore IPv6 anonymization function to pre-fix state
--
-- WARNING: This restores the BUGGY regex [0-9a-f:] from migration 020.
--          IPv6 addresses will NOT be fully anonymized to /64 if this is run.
--          Only roll back if absolutely necessary.
-- ============================================================================

CREATE OR REPLACE FUNCTION anonymize_old_ip_addresses()
RETURNS TABLE (
    anonymized_count INTEGER,
    execution_timestamp TIMESTAMPTZ
) AS $$
DECLARE
    v_consent_log_count INTEGER;
    v_users_count       INTEGER;
    v_total_count       INTEGER;
    v_retention_days    INTEGER := 90;
BEGIN
    UPDATE legal_consent_log
    SET
        ip_address = CASE
            WHEN ip_address ~ '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$' THEN
                REGEXP_REPLACE(ip_address, '^([0-9]+\.[0-9]+)\.[0-9]+\.[0-9]+$', '\1.0.0')
            -- NOTE: [0-9a-f:] is intentionally the original (buggy) state being restored
            WHEN ip_address ~ ':' THEN
                REGEXP_REPLACE(ip_address, '^([0-9a-f:]+:[0-9a-f:]+:[0-9a-f:]+:[0-9a-f:]+):.*$', '\1::')
            ELSE '0.0.0.0'
        END,
        metadata = JSONB_SET(
            COALESCE(metadata, '{}'::JSONB),
            '{ip_anonymized}',
            'true'::JSONB
        )
    WHERE
        consent_timestamp < NOW() - INTERVAL '1 day' * v_retention_days
        AND (
            metadata->>'ip_anonymized' IS NULL
            OR metadata->>'ip_anonymized' = 'false'
        );

    GET DIAGNOSTICS v_consent_log_count = ROW_COUNT;

    UPDATE users
    SET
        consent_ip_address = CASE
            WHEN consent_ip_address ~ '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$' THEN
                REGEXP_REPLACE(consent_ip_address, '^([0-9]+\.[0-9]+)\.[0-9]+\.[0-9]+$', '\1.0.0')
            WHEN consent_ip_address ~ ':' THEN
                REGEXP_REPLACE(consent_ip_address, '^([0-9a-f:]+:[0-9a-f:]+:[0-9a-f:]+:[0-9a-f:]+):.*$', '\1::')
            ELSE '0.0.0.0'
        END
    WHERE
        consent_timestamp < NOW() - INTERVAL '1 day' * v_retention_days
        AND consent_ip_address IS NOT NULL
        AND consent_ip_address NOT LIKE '%.0.0';

    GET DIAGNOSTICS v_users_count = ROW_COUNT;

    v_total_count := v_consent_log_count + v_users_count;

    RETURN QUERY SELECT v_total_count, NOW();
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

COMMENT ON FUNCTION anonymize_old_ip_addresses() IS
'Anonymizes IP addresses older than 90 days to /16 (IPv4) or /64 (IPv6) subnet for GDPR compliance.';

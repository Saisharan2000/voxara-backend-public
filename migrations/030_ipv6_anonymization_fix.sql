-- ============================================================================
-- Migration 030: Fix IPv6 anonymization regex in anonymize_old_ip_addresses()
--
-- Bug introduced in migration 020_add_cron_functions.sql:
--   Character class [0-9a-f:] included ':' which caused the greedy quantifier
--   to span multiple colon-separated groups, leaving partial interface-identifier
--   bits in the anonymized output.
--
--   Example (broken):
--     2001:db8:85a3:0:0:8a2e:370:7334  →  2001:db8:85a3:0:0:8a2e:370::
--
--   Example (correct — this migration):
--     2001:db8:85a3:0:0:8a2e:370:7334  →  2001:db8:85a3:0::
--
-- Fix: [0-9a-f:] → [0-9a-f] in both REGEXP_REPLACE calls so each capture
--      group matches exactly one hex segment (no colon in char class).
--
-- Applied to live prod via Management API on 2026-03-03 before this migration
-- was created. This migration brings the on-disk history into sync with the
-- actual DB state so a full replay from migrations produces the correct result.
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
    -- -----------------------------------------------------------------------
    -- Anonymize IP addresses in legal_consent_log older than retention period
    -- -----------------------------------------------------------------------
    UPDATE legal_consent_log
    SET
        ip_address = CASE
            -- IPv4: keep first two octets, zero out last two  (/16)
            WHEN ip_address ~ '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$' THEN
                REGEXP_REPLACE(
                    ip_address,
                    '^([0-9]+\.[0-9]+)\.[0-9]+\.[0-9]+$',
                    '\1.0.0'
                )
            -- IPv6: keep first 4 groups (/64), zero out interface identifier.
            -- Char class [0-9a-f] (NO colon) so each group matches exactly
            -- one hex segment and capture stops at the correct boundary.
            WHEN ip_address ~ ':' THEN
                REGEXP_REPLACE(
                    ip_address,
                    '^([0-9a-f]+:[0-9a-f]+:[0-9a-f]+:[0-9a-f]+):.*$',
                    '\1::'
                )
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

    -- -----------------------------------------------------------------------
    -- Anonymize consent_ip_address in users table
    -- -----------------------------------------------------------------------
    UPDATE users
    SET
        consent_ip_address = CASE
            WHEN consent_ip_address ~ '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$' THEN
                REGEXP_REPLACE(
                    consent_ip_address,
                    '^([0-9]+\.[0-9]+)\.[0-9]+\.[0-9]+$',
                    '\1.0.0'
                )
            WHEN consent_ip_address ~ ':' THEN
                REGEXP_REPLACE(
                    consent_ip_address,
                    '^([0-9a-f]+:[0-9a-f]+:[0-9a-f]+:[0-9a-f]+):.*$',
                    '\1::'
                )
            ELSE '0.0.0.0'
        END
    WHERE
        consent_timestamp < NOW() - INTERVAL '1 day' * v_retention_days
        AND consent_ip_address IS NOT NULL
        AND consent_ip_address NOT LIKE '%.0.0';

    GET DIAGNOSTICS v_users_count = ROW_COUNT;

    v_total_count := v_consent_log_count + v_users_count;

    RAISE NOTICE
        'Anonymized % IP addresses (% from legal_consent_log, % from users) older than % days',
        v_total_count, v_consent_log_count, v_users_count, v_retention_days;

    RETURN QUERY SELECT v_total_count, NOW();
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

COMMENT ON FUNCTION anonymize_old_ip_addresses() IS
'Anonymizes IP addresses older than 90 days to /16 (IPv4) or /64 (IPv6) subnet for GDPR compliance. Fixed in migration 030 (regex bug from 020).';

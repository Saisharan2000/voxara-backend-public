-- ============================================================================
-- PATCH: Fix IPv6 anonymization regex in anonymize_old_ip_addresses()
-- 
-- Bug: character class [0-9a-f:] included ':' which caused the greedy
--      quantifier to span multiple colon-separated groups, leaving partial
--      interface-identifier bits in the anonymized output.
--      e.g. 2001:db8:85a3:0:0:8a2e:370:7334 → 2001:db8:85a3:0:0:8a2e:370::
--      (correct result: 2001:db8:85a3:0::)
--
-- Fix: changed [0-9a-f:] → [0-9a-f] in both REGEXP_REPLACE calls so each
--      capture group matches exactly one hex segment.
--
-- Applies to: prod Supabase (eqfrzlxwhqiayawvamdy)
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
    UPDATE legal_consent_log
    SET 
        ip_address = CASE
            -- IPv4: Keep first two octets, zero out last two
            WHEN ip_address ~ '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$' THEN
                REGEXP_REPLACE(ip_address, '^([0-9]+\.[0-9]+)\.[0-9]+\.[0-9]+$', '\1.0.0')
            -- IPv6: Keep first 4 groups (/64 mask), zero out interface identifier.
            -- IMPORTANT: char class is [0-9a-f] (no colon) so each group matches
            -- exactly one hex segment and the capture stops at the right boundary.
            WHEN ip_address ~ ':' THEN
                REGEXP_REPLACE(ip_address, '^([0-9a-f]+:[0-9a-f]+:[0-9a-f]+:[0-9a-f]+):.*$', '\1::')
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
        AND consent_ip_address NOT LIKE '%.0.0';
    
    GET DIAGNOSTICS v_users_count = ROW_COUNT;
    
    v_total_count := v_consent_log_count + v_users_count;
    
    RAISE NOTICE 'Anonymized % IP addresses (% from legal_consent_log, % from users) older than % days', 
        v_total_count, v_consent_log_count, v_users_count, v_retention_days;
    
    RETURN QUERY SELECT v_total_count, NOW();
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

COMMENT ON FUNCTION anonymize_old_ip_addresses() IS 
'Anonymizes IP addresses older than 90 days to /16 (IPv4) or /64 (IPv6) subnet for GDPR compliance.';

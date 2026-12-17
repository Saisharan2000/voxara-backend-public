-- 052 — Atomic Lexi monthly-quota consume (closes the check-then-increment TOCTOU race).
--
-- The old flow read lexi_usage.query_count, checked the cap, then incremented
-- AFTER the LLM call — so concurrent requests could read the same stale count and
-- all slip past the monthly cap. These RPCs reserve a slot atomically under a row
-- lock (consume) and refund it if a downstream step fails. Applied to DEV + PROD
-- 2026-06-24 via MCP; this file is the repo record.

-- Reserve one query: returns the new count if allowed, or -1 if over the cap.
CREATE OR REPLACE FUNCTION public.consume_lexi_quota(p_user_id uuid, p_period text, p_limit integer)
RETURNS integer
LANGUAGE plpgsql
AS $$
DECLARE
    v_count integer;
BEGIN
    INSERT INTO lexi_usage (user_id, period, query_count, updated_at)
    VALUES (p_user_id, p_period, 0, now())
    ON CONFLICT (user_id, period) DO NOTHING;

    SELECT query_count INTO v_count
    FROM lexi_usage
    WHERE user_id = p_user_id AND period = p_period
    FOR UPDATE;

    IF p_limit IS NOT NULL AND v_count >= p_limit THEN
        RETURN -1;  -- over cap; not consumed
    END IF;

    UPDATE lexi_usage
    SET query_count = query_count + 1, updated_at = now()
    WHERE user_id = p_user_id AND period = p_period;

    RETURN v_count + 1;
END;
$$;

-- Refund one consumed slot when a downstream step fails after a successful consume.
CREATE OR REPLACE FUNCTION public.refund_lexi_usage(p_user_id uuid, p_period text)
RETURNS integer
LANGUAGE plpgsql
AS $$
DECLARE
    v_count integer;
BEGIN
    UPDATE lexi_usage
    SET query_count = GREATEST(0, query_count - 1), updated_at = now()
    WHERE user_id = p_user_id AND period = p_period
    RETURNING query_count INTO v_count;
    RETURN COALESCE(v_count, 0);
END;
$$;

-- Only the service_role (admin client) may call these.
REVOKE EXECUTE ON FUNCTION public.consume_lexi_quota(uuid, text, integer) FROM PUBLIC, anon, authenticated;
REVOKE EXECUTE ON FUNCTION public.refund_lexi_usage(uuid, text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.consume_lexi_quota(uuid, text, integer) TO service_role;
GRANT EXECUTE ON FUNCTION public.refund_lexi_usage(uuid, text) TO service_role;

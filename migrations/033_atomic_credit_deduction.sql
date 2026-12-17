-- Migration 033: Atomic credit deduction RPC
-- Replaces two-round-trip optimistic lock in credit_guard.py with a
-- single atomic UPDATE … WHERE credits >= p_amount RETURNING credits.
--
-- Eliminates the TOCTOU window between assert_sufficient_credits (SELECT)
-- and deduct_credits (UPDATE) that allowed double-spending under concurrent load.
--
-- Returns the post-deduction balance so callers can log it without a follow-up SELECT.
-- Raises P0001 (plpgsql exception) with code INSUFFICIENT_CREDITS when the user
-- has fewer credits than requested — caught and re-raised as InsufficientCreditsError
-- in credit_guard.py.

CREATE OR REPLACE FUNCTION decrement_user_credits(
    p_user_id UUID,
    p_amount  INTEGER
) RETURNS INTEGER
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
DECLARE
    v_new_balance INTEGER;
BEGIN
    -- Single atomic statement: deduct only if balance is sufficient.
    -- RETURNING captures the post-update value in one round trip.
    UPDATE user_profiles
    SET    transcription_credits = transcription_credits - p_amount
    WHERE  user_id               = p_user_id
      AND  transcription_credits >= p_amount
    RETURNING transcription_credits INTO v_new_balance;

    -- If no row was updated the user either doesn't exist or has < p_amount credits.
    IF NOT FOUND THEN
        RAISE EXCEPTION 'INSUFFICIENT_CREDITS'
            USING ERRCODE = 'P0001',
                  DETAIL  = format(
                      'user_id=%s requested=%s',
                      p_user_id, p_amount
                  );
    END IF;

    RETURN v_new_balance;
END;
$$;

-- Grant execute to service_role so the backend can call it.
GRANT EXECUTE ON FUNCTION decrement_user_credits(UUID, INTEGER)
    TO service_role;

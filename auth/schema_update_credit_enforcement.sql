-- =============================================================================
-- Credit Enforcement Schema Update
-- Adds database function for atomic credit deduction
-- =============================================================================

-- Function: Atomic credit decrement with negative balance prevention
CREATE OR REPLACE FUNCTION decrement_user_credits(
    p_user_id UUID,
    p_amount INT
) RETURNS BOOLEAN AS $$
DECLARE
    current_credits INT;
BEGIN
    -- Get current credits with row lock
    SELECT transcription_credits INTO current_credits
    FROM user_profiles
    WHERE user_id = p_user_id
    FOR UPDATE;
    
    -- Check if user exists
    IF NOT FOUND THEN
        RAISE EXCEPTION 'User profile not found: %', p_user_id;
    END IF;
    
    -- Check if sufficient credits (prevent negative balance)
    IF current_credits < p_amount THEN
        RAISE EXCEPTION 'Insufficient credits: has %, needs %', current_credits, p_amount;
    END IF;
    
    -- Deduct credits
    UPDATE user_profiles
    SET transcription_credits = transcription_credits - p_amount,
        updated_at = NOW()
    WHERE user_id = p_user_id;
    
    RETURN TRUE;
END;
$$ LANGUAGE plpgsql;

-- Add CHECK constraint to prevent negative credits (belt-and-suspenders)
-- Note: This constraint is also in schema_update_user_profiles.sql
-- Using IF NOT EXISTS equivalent via DO block
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'check_credits_non_negative'
    ) THEN
        ALTER TABLE user_profiles
        ADD CONSTRAINT check_credits_non_negative
        CHECK (transcription_credits >= 0);
    END IF;
END $$;

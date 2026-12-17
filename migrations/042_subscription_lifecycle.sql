-- Migration 042: Subscription lifecycle columns (Track 44)
--
-- Adds subscription_state, plan_id, cancel_at_period_end, and
-- subscription_expires_at to the users table.  These columns are written
-- by the RevenueCat webhook handler and the confirm-purchase fast-path.
-- Without them both endpoints silently fail (C1 audit finding).

ALTER TABLE users
  ADD COLUMN IF NOT EXISTS subscription_state TEXT NOT NULL DEFAULT 'free',
  ADD COLUMN IF NOT EXISTS plan_id            TEXT NOT NULL DEFAULT 'free',
  ADD COLUMN IF NOT EXISTS cancel_at_period_end BOOLEAN NOT NULL DEFAULT FALSE,
  ADD COLUMN IF NOT EXISTS subscription_expires_at TIMESTAMPTZ;

-- Index for the safety-net cron (I1) that expires overdue subscriptions.
CREATE INDEX IF NOT EXISTS idx_users_sub_expires
  ON users (subscription_expires_at)
  WHERE subscription_expires_at IS NOT NULL;

COMMENT ON COLUMN users.subscription_state IS 'RevenueCat-derived state: free|active|canceled|grace';
COMMENT ON COLUMN users.plan_id IS 'PlanId enum value: free|student|professional|power|power_unlimited';
COMMENT ON COLUMN users.cancel_at_period_end IS 'True when user canceled but period has not ended';
COMMENT ON COLUMN users.subscription_expires_at IS 'End of current billing period (NULL for free users)';

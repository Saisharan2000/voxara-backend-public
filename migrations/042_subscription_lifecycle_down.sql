-- Rollback migration 042
DROP INDEX IF EXISTS idx_users_sub_expires;
ALTER TABLE users
  DROP COLUMN IF EXISTS subscription_state,
  DROP COLUMN IF EXISTS plan_id,
  DROP COLUMN IF EXISTS cancel_at_period_end,
  DROP COLUMN IF EXISTS subscription_expires_at;

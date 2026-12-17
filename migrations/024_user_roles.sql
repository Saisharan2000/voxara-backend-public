-- Migration 024: User Roles for Authorization
-- Purpose: Add role-based access control for analytics dashboard (Track 10)
-- Date: February 13, 2026
-- Dependencies: 001_initial_schema.sql (users table)
-- Status: Ready for production

-- ============================================================================
-- ADD ROLE COLUMN TO USERS TABLE
-- ============================================================================
-- Roles:
--   - 'user': Regular user (default) - Can only access their own data
--   - 'admin': System administrator - Can access analytics + user management
--   - 'founder': Founder/CEO - Full access to analytics dashboard
-- ============================================================================

ALTER TABLE users 
ADD COLUMN IF NOT EXISTS role VARCHAR(20) NOT NULL DEFAULT 'user'
CHECK (role IN ('user', 'admin', 'founder'));

-- Create index for role-based queries (used by authorization middleware)
CREATE INDEX IF NOT EXISTS idx_users_role ON users(role);

-- ============================================================================
-- SET FOUNDER USER (UPDATE THIS WITH YOUR EMAIL)
-- ============================================================================
-- IMPORTANT: Replace 'founder@voicenotesai.com' with the actual founder's email
-- This user will have full access to the analytics dashboard
-- ============================================================================

-- Option 1: Set founder by email (recommended)
UPDATE users 
SET role = 'founder' 
WHERE email = 'founder@example.com';

-- Option 2: Set founder by user ID (if you know it)
-- UPDATE users 
-- SET role = 'founder' 
-- WHERE id = 'your-user-id-here';

-- Option 3: Set founder interactively (uncomment to test locally)
DO $$
BEGIN
    -- Check if any founder exists
    IF NOT EXISTS (SELECT 1 FROM users WHERE role = 'founder') THEN
        -- If no founder exists, set the first user as founder (DEV ONLY)
        UPDATE users 
        SET role = 'founder' 
        WHERE id = (SELECT id FROM users ORDER BY created_at ASC LIMIT 1);
        
        RAISE NOTICE 'First user has been set as founder. Update this in production!';
    END IF;
END $$;

-- ============================================================================
-- ROW LEVEL SECURITY (RLS) POLICIES
-- ============================================================================
-- Ensure analytics data can only be accessed by founders/admins
-- ============================================================================

-- Enable RLS on analytics_daily_snapshots table
ALTER TABLE analytics_daily_snapshots ENABLE ROW LEVEL SECURITY;

-- Policy: Only founders and admins can SELECT analytics snapshots
CREATE POLICY analytics_founder_admin_select 
ON analytics_daily_snapshots
FOR SELECT 
USING (
    EXISTS (
        SELECT 1 FROM users 
        WHERE users.id = auth.uid() 
        AND users.role IN ('founder', 'admin')
    )
);

-- Policy: Only founders and admins can INSERT analytics snapshots (for the cron job)
CREATE POLICY analytics_founder_admin_insert 
ON analytics_daily_snapshots
FOR INSERT 
WITH CHECK (
    EXISTS (
        SELECT 1 FROM users 
        WHERE users.id = auth.uid() 
        AND users.role IN ('founder', 'admin')
    )
);

-- Policy: Only founders and admins can UPDATE analytics snapshots
CREATE POLICY analytics_founder_admin_update 
ON analytics_daily_snapshots
FOR UPDATE 
USING (
    EXISTS (
        SELECT 1 FROM users 
        WHERE users.id = auth.uid() 
        AND users.role IN ('founder', 'admin')
    )
);

-- Note: No DELETE policy - analytics snapshots should never be deleted (audit trail)

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON COLUMN users.role IS 'User role for authorization: user (default), admin, or founder. Used by analytics dashboard access control.';

-- ============================================================================
-- VERIFICATION QUERIES
-- ============================================================================

-- Test query: Check which users have special roles
-- SELECT id, email, role, created_at 
-- FROM users 
-- WHERE role IN ('founder', 'admin')
-- ORDER BY created_at ASC;

-- Test query: Count users by role
-- SELECT role, COUNT(*) AS count 
-- FROM users 
-- GROUP BY role 
-- ORDER BY count DESC;

-- Test query: Verify RLS policies exist
-- SELECT schemaname, tablename, policyname, qual 
-- FROM pg_policies 
-- WHERE tablename = 'analytics_daily_snapshots';

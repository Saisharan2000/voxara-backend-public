-- Migration 024 Rollback: Remove User Roles
-- Purpose: Rollback user roles and analytics RLS policies
-- Date: February 13, 2026

-- Drop RLS policies on analytics_daily_snapshots
DROP POLICY IF EXISTS analytics_founder_admin_select ON analytics_daily_snapshots;
DROP POLICY IF EXISTS analytics_founder_admin_insert ON analytics_daily_snapshots;
DROP POLICY IF EXISTS analytics_founder_admin_update ON analytics_daily_snapshots;

-- Disable RLS on analytics_daily_snapshots
ALTER TABLE analytics_daily_snapshots DISABLE ROW LEVEL SECURITY;

-- Drop index on role column
DROP INDEX IF EXISTS idx_users_role;

-- Remove role column from users table
ALTER TABLE users DROP COLUMN IF EXISTS role;

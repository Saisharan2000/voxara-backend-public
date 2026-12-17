-- Migration 023 Rollback: Drop Analytics Daily Snapshots Table
-- Purpose: Rollback analytics snapshots table creation
-- Date: February 13, 2026

-- Drop trigger
DROP TRIGGER IF EXISTS analytics_snapshots_updated_at ON analytics_daily_snapshots;

-- Drop trigger function
DROP FUNCTION IF EXISTS update_analytics_snapshots_updated_at();

-- Drop indexes (cascade will handle this, but explicit for clarity)
DROP INDEX IF EXISTS idx_analytics_snapshots_date_desc;
DROP INDEX IF EXISTS idx_analytics_snapshots_created_at;

-- Drop table
DROP TABLE IF EXISTS analytics_daily_snapshots CASCADE;

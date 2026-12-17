-- Migration 001 DOWN: Rollback Initial Schema
-- Purpose: Remove all tables and policies created in migration 001
-- Date: February 1, 2026

-- Drop tables in reverse order (CASCADE will drop policies automatically)
DROP TABLE IF EXISTS invoices CASCADE;
DROP TABLE IF EXISTS credit_transactions CASCADE;
DROP TABLE IF EXISTS credits CASCADE;
DROP TABLE IF EXISTS subscriptions CASCADE;
DROP TABLE IF EXISTS transcripts CASCADE;
DROP TABLE IF EXISTS sessions CASCADE;
DROP TABLE IF EXISTS users CASCADE;

-- Rollback complete

# Database Setup Guide

## Problem Identified

**Root Cause of Stuck Commands:**
- Supabase Python client cannot execute raw SQL migrations
- Tests try to query tables that don't exist yet
- Connection attempts hang waiting for non-existent table responses

## Required Setup Steps

### Step 1: Apply Migrations to Supabase

The SQL migration files are ready but need to be applied manually via Supabase dashboard:

1. Go to: https://wlreivmyiytittqbaius.supabase.co/project/wlreivmyiytittqbaius/sql
2. Open SQL Editor
3. Run these migration files in order:

**Migration 001 - Initial Schema** (`migrations/001_initial_schema.sql`):
- Creates 7 tables: users, sessions, transcripts, subscriptions, credits, credit_transactions, invoices
- Enables RLS policies
- Creates indexes

**Migration 002 - pgvector Setup** (`migrations/002_pgvector_setup.sql`):
- Enables vector extension
- Creates knowledge_chunks table
- Creates vector indexes

### Step 2: Verify Tables Created

After running migrations, verify in Supabase dashboard:
- Table Editor should show all 8 tables
- RLS should be enabled on all tables

### Step 3: Create Migrations Version Table (Optional)

For version tracking, create this table:

```sql
CREATE TABLE IF NOT EXISTS migrations_version (
    id SERIAL PRIMARY KEY,
    version INTEGER NOT NULL UNIQUE,
    applied_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Record applied migrations
INSERT INTO migrations_version (version) VALUES (1), (2)
ON CONFLICT (version) DO NOTHING;
```

## Alternative: Use Supabase CLI

If you have Supabase CLI installed:

```bash
# Initialize Supabase locally
supabase init

# Link to remote project
supabase link --project-ref wlreivmyiytittqbaius

# Push migrations
supabase db push

# Or apply specific migration
supabase db execute --file migrations/001_initial_schema.sql
supabase db execute --file migrations/002_pgvector_setup.sql
```

## After Setup

Once migrations are applied, you can:

1. **Test connection:**
   ```bash
   python -c "from core.database.connection import check_connection; check_connection()"
   ```

2. **Run tests:**
   ```bash
   pytest tests/database/ -v
   ```

3. **Check migration status:**
   ```bash
   python -m core.database.migrations status
   ```

## Why Commands Were Hanging

1. **Missing supabase package** - Not installed initially
2. **No tables in database** - Queries waiting for non-existent tables
3. **Connection timeouts** - Network waits with no response
4. **Test imports** - Trying to test against empty database

## Next Steps

1. Apply migrations via Supabase SQL Editor (5 minutes)
2. Verify tables exist in dashboard
3. Run test suite to validate implementation
4. Update AGENT_COLLABORATION.md with results

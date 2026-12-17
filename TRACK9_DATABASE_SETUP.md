# Track 9 Database Setup Instructions

## Phase 9.2 Test Results Summary

**Status:** 15/28 tests passing ✅  
**Blocker:** Missing database columns for soft-delete integration

## Required Migration

Run migration **021** to add soft-delete columns to Track 9 tables:

```bash
# Navigate to backend_v2
cd backend_v2

# Apply migration via Supabase CLI or SQL editor
supabase db push migrations/021_add_soft_delete_track9.sql
```

### OR via Supabase Dashboard:

1. Go to Supabase Dashboard → SQL Editor
2. Copy contents of `migrations/021_add_soft_delete_track9.sql`
3. Execute the SQL
4. Verify success message: "Migration 021 completed successfully!"

## What This Migration Does

### 1. **transcripts table**
```sql
ALTER TABLE transcripts 
ADD COLUMN is_deleted BOOLEAN DEFAULT FALSE NOT NULL,
ADD COLUMN deleted_at TIMESTAMP WITH TIME ZONE;
```

### 2. **knowledge_connections table**
```sql
ALTER TABLE knowledge_connections 
ADD COLUMN is_deleted BOOLEAN DEFAULT FALSE NOT NULL,
ADD COLUMN deleted_at TIMESTAMP WITH TIME ZONE,
ADD COLUMN updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW();
```

### 3. **Indexes**
- `idx_transcripts_is_deleted` - Fast filtering of active transcripts
- `idx_knowledge_connections_is_deleted` - Fast filtering of active connections

## After Migration

Re-run tests:
```bash
pytest tests/test_knowledge_api.py -v
```

**Expected Results:**
- All 28 tests should pass ✅
- Soft-delete integration working
- Graph traversal operational

## Current Test Status (Before Migration)

### ✅ Passing (15 tests)
- Node CRUD: create, list, get, update
- Embedding generation (384 dimensions)
- Validation: node types, connection types, self-connection prevention
- Graph traversal: depth limiting, not found handling
- Semantic similarity detection

### ❌ Failing (13 tests) - **Will be fixed by migration**
- 8 tests: `knowledge_connections.is_deleted` missing
- 1 test: Source transcript foreign key (requires transcript in test data)
- 1 test: Soft-delete via trash table (Track 8 integration)
- 1 test: Version history (Track 7 auto-versioning trigger)
- 2 errors: Missing pytest-benchmark plugin (optional performance tests)

## Additional Notes

### Trash Table Schema
The `trash` table from Track 8 should have this structure:
```sql
CREATE TABLE trash (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    entity_type TEXT NOT NULL,
    entity_id UUID NOT NULL,
    data JSONB NOT NULL,  -- Full entity snapshot
    deleted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_by UUID REFERENCES users(id),
    user_id UUID NOT NULL REFERENCES users(id)
);
```

If this table has issues, check migration **013_trash.sql**.

### Optional: Install pytest-benchmark
For performance tests:
```bash
pip install pytest-benchmark
```

Then mark performance tests will run automatically.

## Rollback (If Needed)

```bash
supabase db push migrations/021_add_soft_delete_track9_down.sql
```

This removes the added columns safely.

---

**Next Steps After Migration:**
1. ✅ Run migration 021
2. ✅ Verify all 28 tests pass
3. ✅ Test Phase 9.1 (Transcripts API)
4. ✅ Mark Phase 9.2 as complete
5. → Proceed to Phase 9.3 (Knowledge Search Engine)

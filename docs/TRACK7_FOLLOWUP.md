# Track 7 Follow-Up Tasks

**Purpose:** Complete Track 7 database foundation setup and maintenance

---

## Task 1: Enable pg_cron and Schedule Dashboard Refresh

### Step 1.1: Check if pg_cron is enabled

Run in Supabase SQL Editor:
```sql
SELECT * FROM pg_extension WHERE extname = 'pg_cron';
```

If no results, enable it:
```sql
CREATE EXTENSION IF NOT EXISTS pg_cron;
```

### Step 1.2: Schedule Dashboard Refresh (Every 5 Minutes)

Copy commands from `migrations/017_founder_dashboard_view.sql`:

```sql
-- Schedule refresh every 5 minutes
SELECT cron.schedule(
    'refresh-founder-dashboard',
    '*/5 * * * *', -- Every 5 minutes
    $$SELECT refresh_founder_dashboard();$$
);

-- Verify scheduled job
SELECT * FROM cron.job WHERE jobname = 'refresh-founder-dashboard';
```

### Step 1.3: Verify Job Execution

Check job run history:
```sql
SELECT * FROM cron.job_run_details 
WHERE jobid = (SELECT jobid FROM cron.job WHERE jobname = 'refresh-founder-dashboard')
ORDER BY start_time DESC 
LIMIT 10;
```

Check dashboard freshness:
```sql
SELECT last_refreshed_at 
FROM founder_dashboard_metrics;
```

---

## Task 2: Populate Knowledge Node Embeddings

### Step 2.1: Run Migration 018 (Schema Fix)

**IMPORTANT:** Track 7 created embeddings with 1536 dimensions (OpenAI), but we're using FREE local embeddings with 384 dimensions (Sentence Transformers).

Run in Supabase SQL Editor:
```sql
-- See: migrations/018_embedding_dimension_fix.sql
-- This changes VECTOR(1536) → VECTOR(384)
```

Copy and paste the entire `018_embedding_dimension_fix.sql` file into Supabase SQL Editor and run it.

### Step 2.2: Install Sentence Transformers

```bash
pip install sentence-transformers
```

**Benefits:**
- ✅ **FREE** - No API costs ever
- ✅ **Private** - Data never leaves your server
- ✅ **Fast** - ~10ms per embedding on CPU
- ✅ **No API key needed** - Completely offline
- ✅ **Small** - 120MB model (one-time download)

### Step 2.3: Run Embedding Population

```bash
cd backend_v2

# Dry run first (see what will happen)
python scripts/populate_embeddings.py --dry-run

# Generate embeddings (FREE, local, no API key!)
python scripts/populate_embeddings.py
```

**Model Details:**
- Model: all-MiniLM-L6-v2
- Dimensions: 384
- Size: ~120MB
- Speed: ~10ms per embedding
- Quality: Excellent for personal knowledge search

---

## Task 3: Monitor Materialized View Performance

### Step 3.1: Check View Refresh Time

```sql
-- Time a manual refresh
EXPLAIN ANALYZE REFRESH MATERIALIZED VIEW founder_dashboard_metrics;
```

Target: <5 seconds for refresh

### Step 3.2: Check Query Performance

```sql
-- Time a dashboard query
EXPLAIN ANALYZE 
SELECT * FROM founder_dashboard_metrics;
```

Target: <20ms

### Step 3.3: Monitor View Staleness

Create monitoring query:
```sql
SELECT 
    last_refreshed_at,
    NOW() - last_refreshed_at AS staleness,
    CASE 
        WHEN NOW() - last_refreshed_at > INTERVAL '10 minutes' THEN '⚠️ STALE'
        ELSE '✅ FRESH'
    END AS status
FROM founder_dashboard_metrics;
```

---

## Task 4: Maintenance Procedures

### Daily Checks

1. **Trash Purge Job** (manual for now)
   ```sql
   -- Find items ready for purge
   SELECT COUNT(*) 
   FROM trash 
   WHERE purge_at <= NOW();
   
   -- Purge items (permanently delete)
   DELETE FROM trash 
   WHERE purge_at <= NOW();
   ```

2. **Expired Sessions Cleanup**
   ```sql
   -- Find expired sessions
   SELECT COUNT(*) 
   FROM sessions 
   WHERE expires_at < NOW();
   
   -- Archive or delete (based on retention policy)
   UPDATE sessions 
   SET status = 'expired' 
   WHERE expires_at < NOW();
   ```

### Weekly Checks

1. **Cost Tracking Accuracy**
   ```sql
   SELECT 
       tracking_date,
       (tts_cost_cents + asr_cost_cents + llm_cost_cents + 
        embedding_cost_cents + storage_cost_cents) / 100.0 AS total_cost_usd
   FROM cost_tracking 
   ORDER BY tracking_date DESC 
   LIMIT 7;
   ```

2. **Dashboard Metrics Validation**
   ```sql
   SELECT 
       (platform_metrics->>'total_active_users')::int AS users,
       (platform_metrics->>'total_transcripts')::int AS transcripts,
       (platform_metrics->>'total_knowledge_nodes')::int AS nodes
   FROM founder_dashboard_metrics;
   ```

### Monthly Checks

1. **Legal Consent Coverage**
   ```sql
   -- Users without consent version
   SELECT COUNT(*) 
   FROM users 
   WHERE legal_consent_version IS NULL 
   AND is_active = TRUE;
   ```

2. **Version History Growth**
   ```sql
   SELECT 
       COUNT(*) AS total_versions,
       COUNT(DISTINCT node_id) AS versioned_nodes,
       AVG(version_number) AS avg_versions_per_node
   FROM knowledge_node_versions;
   ```

---

## Task 5: Production Ready Checklist

Before deploying Track 8-11:

- [ ] pg_cron enabled and dashboard refresh scheduled
- [ ] Embeddings populated for existing knowledge_nodes
- [ ] Materialized view refresh <5 seconds
- [ ] Dashboard query <20ms
- [ ] Trash purge job scheduled (or manual procedure documented)
- [ ] Backup/restore tested for new tables
- [ ] Admin email updated in RLS policies (change from 'admin@voicenotesai.com' if needed)
- [ ] Monitoring alerts configured for:
  - Dashboard staleness (>10 minutes)
  - Trash table growth (>10,000 items)
  - Cost tracking gaps (missing days)

---

## Optional Improvements

### 1. Automated Trash Purge

Create pg_cron job:
```sql
SELECT cron.schedule(
    'purge-trash-items',
    '0 2 * * *', -- Daily at 2 AM
    $$DELETE FROM trash WHERE purge_at <= NOW();$$
);
```

### 2. Embedding Re-generation on Edit

Create trigger:
```sql
CREATE OR REPLACE FUNCTION invalidate_embedding()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.content != OLD.content OR NEW.title != OLD.title THEN
        NEW.embedding := NULL; -- Forces re-generation
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER invalidate_embedding_on_edit
    BEFORE UPDATE ON knowledge_nodes
    FOR EACH ROW
    EXECUTE FUNCTION invalidate_embedding();
```

### 3. Session Cleanup Job

```sql
SELECT cron.schedule(
    'cleanup-expired-sessions',
    '0 3 * * *', -- Daily at 3 AM
    $$UPDATE sessions SET status = 'expired' WHERE expires_at < NOW();$$
);
```

---

## Troubleshooting

### Issue: Dashboard view not refreshing

**Check:**
```sql
SELECT * FROM cron.job WHERE jobname = 'refresh-founder-dashboard';
SELECT * FROM cron.job_run_details ORDER BY start_time DESC LIMIT 5;
```

**Fix:** Manually refresh
```sql
REFRESH MATERIALIZED VIEW founder_dashboard_metrics;
```

### Issue: Embedding population slow

**Solution:**
- Use batch processing (50 nodes at a time)
- Implement rate limiting (500 requests/min for OpenAI)
- Consider using async/parallel processing

### Issue: RLS policies blocking operations

**Debug:**
```sql
-- Check current user context
SELECT current_user, auth.uid();

-- Temporarily disable RLS (admin only)
ALTER TABLE knowledge_nodes DISABLE ROW LEVEL SECURITY;
-- ... perform operation ...
ALTER TABLE knowledge_nodes ENABLE ROW LEVEL SECURITY;
```

---

## Next Steps After Follow-Up Complete

Once all follow-up tasks complete, proceed with:
- **Track 8:** Legal Compliance (ToS acceptance UI + audit log)
- **Track 9:** Knowledge Agent (AI extraction + graph queries)
- **Track 10:** Founder Analytics (Dashboard frontend)
- **Track 11:** Frontend (User-facing UI for all features)

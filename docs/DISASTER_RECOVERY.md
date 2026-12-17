# Disaster Recovery & Point-in-Time Recovery (PITR)

**Track 8 Phase 8.5 - PITR Documentation**

This document describes the disaster recovery strategy for the Voice Notes AI database, including Point-in-Time Recovery (PITR) procedures, backup verification, and recovery testing.

---

## Table of Contents

1. [Overview](#overview)
2. [Backup Strategy](#backup-strategy)
3. [Point-in-Time Recovery (PITR)](#point-in-time-recovery-pitr)
4. [Recovery Procedures](#recovery-procedures)
5. [Verification & Testing](#verification--testing)
6. [Troubleshooting](#troubleshooting)
7. [Disaster Scenarios](#disaster-scenarios)

---

## Overview

### Recovery Objectives

**RTO (Recovery Time Objective):** <30 minutes
- Target time to restore service after incident
- Includes detection, decision-making, and restore execution

**RPO (Recovery Point Objective):** <5 minutes  
- Maximum acceptable data loss
- Supabase PITR supports granularity down to 1 second

### Backup Infrastructure

**Platform:** Supabase (PostgreSQL with continuous archiving)
- **Backup Method:** Continuous WAL (Write-Ahead Log) archiving
- **Backup Frequency:** Real-time (continuous streaming)
- **Retention Period:** 7 days (Pro plan minimum, can be extended)
- **Geographic Redundancy:** Multi-AZ with cross-region backups
- **Encryption:** AES-256 encryption at rest and in transit

---

## Backup Strategy

### Automated Backups

Supabase automatically performs:

1. **Full Daily Backups**
   - Complete database snapshot
   - Taken at 00:00 UTC daily
   - Compressed and encrypted
   - Stored in object storage (S3-compatible)

2. **Continuous WAL Archiving** 
   - Transaction logs streamed in real-time
   - Enables point-in-time recovery to any second
   - Archived every 5 minutes or when 16MB threshold reached
   - Replicated to multiple availability zones

3. **Incremental Backups**
   - Delta changes since last full backup
   - Reduces storage costs and backup time
   - Automatically managed by Supabase

### Backup Scope

**Included in Backups:**
- ✅ All database tables (users, sessions, transcriptions, etc.)
- ✅ Indexes and constraints
- ✅ PostgreSQL extensions (pgvector, pg_cron, etc.)
- ✅ Row-level security (RLS) policies
- ✅ Database functions and triggers
- ✅ User permissions and roles

**NOT Included in Backups:**
- ❌ Audio files (stored in S3 with separate versioning)
- ❌ Application logs (stored externally)
- ❌ Third-party service data (Stripe, Apple, Google Play)

### Backup Verification

**Automated Checks (via script):**
- Verify PITR is enabled
- Check latest backup timestamp (<24 hours)
- Confirm backup size is reasonable
- Validate WAL archiving status

**Manual Verification (monthly):**
- Perform test restore to staging environment
- Validate data integrity post-restore
- Document recovery time metrics

---

## Point-in-Time Recovery (PITR)

### What is PITR?

Point-in-Time Recovery allows you to restore the database to **any specific moment** within the retention window (last 7 days).

**Use Cases:**
- Accidental data deletion (e.g., admin runs DELETE without WHERE clause)
- Corruption from buggy deployment
- Malicious activity or data breach
- Rollback after failed migration

**Granularity:** Down to 1 second precision

### PITR Availability

**Supabase Plans:**
- ❌ **Free Tier:** No PITR (daily snapshots only)
- ✅ **Pro Plan:** 7 days PITR (our current plan)
- ✅ **Team Plan:** 14 days PITR
- ✅ **Enterprise:** Custom retention (up to 30 days)

**Current Status:** PITR enabled with 7-day retention

---

## Recovery Procedures

### Scenario 1: Point-in-Time Recovery (Full Database)

**When to use:** Accidental data loss, corruption, or need to rollback entire database.

#### Step 1: Identify Target Recovery Time

1. Determine when the incident occurred
2. Choose a recovery point **BEFORE** the incident
3. Example: Bug deployed at 14:30 UTC → recover to 14:25 UTC

#### Step 2: Access Supabase Dashboard

1. Navigate to [Supabase Dashboard](https://supabase.com/dashboard)
2. Select project: `voice-notes-ai-prod`
3. Go to **Database** → **Backups** tab

#### Step 3: Initiate PITR

1. Click **"Point-in-Time Recovery"** button
2. Select recovery point:
   - **Date:** YYYY-MM-DD
   - **Time:** HH:MM:SS (UTC timezone)
3. Review impact:
   - All data after chosen time will be lost
   - Connection string remains the same (in-place restore)
4. Type `RESTORE` to confirm
5. Click **"Restore Database"**

#### Step 4: Monitor Recovery Progress

1. Progress bar shows restore status
2. Estimated time: 10-30 minutes (depends on database size)
3. Database is **read-only** during restore
4. Frontend/backend will show connection errors during restore

#### Step 5: Verify Recovery

1. Check database timestamp:
   ```sql
   SELECT NOW();  -- Should match recovery point
   ```

2. Verify data integrity:
   ```sql
   SELECT COUNT(*) FROM users;
   SELECT COUNT(*) FROM sessions;
   -- Compare with expected counts
   ```

3. Test application functionality:
   - User login
   - Session creation
   - Transcription retrieval

#### Step 6: Resume Operations

1. Notify team that recovery is complete
2. Monitor logs for errors
3. Verify no data anomalies
4. Document incident and recovery in postmortem

### Scenario 2: Table-Level Recovery

**When to use:** Only specific table(s) affected, want to minimize data loss.

**Note:** Supabase doesn't support native table-level PITR. Use this workaround:

#### Option A: Restore to Staging + Export Table

1. Create temporary project in Supabase (staging)
2. Perform PITR restore to staging project
3. Export affected table(s):
   ```bash
   pg_dump -h staging.supabase.co -U postgres -d postgres -t users > users_backup.sql
   ```
4. Import to production:
   ```bash
   psql -h production.supabase.co -U postgres -d postgres < users_backup.sql
   ```

#### Option B: Query Staging + Manual Reconciliation

1. Restore to staging (as above)
2. Query missing/corrupted rows in staging
3. Manually INSERT/UPDATE rows in production
4. Faster than full export/import for small datasets

### Scenario 3: Accidental Row Deletion

**When to use:** Specific rows deleted, know the timestamp.

#### Quick Recovery (if soft-delete enabled - Phase 8.1)

1. Check `trash` table:
   ```sql
   SELECT * FROM trash 
   WHERE table_name = 'sessions' 
   AND deleted_at > '2026-02-10 14:00:00';
   ```

2. Restore from trash:
   ```sql
   -- Restore soft-deleted session
   UPDATE sessions 
   SET is_deleted = FALSE, deleted_at = NULL 
   WHERE id = 'deleted-session-id';
   
   -- Remove from trash
   DELETE FROM trash WHERE entity_id = 'deleted-session-id';
   ```

#### PITR Recovery (if hard-deleted or trash purged)

1. Follow [Scenario 2 Option B](#option-b-query-staging--manual-reconciliation)
2. Query deleted rows from staging
3. Re-insert into production

---

## Verification & Testing

### Automated Verification Script

Run this script **weekly** to verify PITR status:

```bash
cd backend_v2
python scripts/verify_pitr_status.py
```

**Checks performed:**
1. ✅ PITR is enabled
2. ✅ Latest backup timestamp (<24 hours)
3. ✅ WAL archiving status (healthy)
4. ✅ Backup retention period (≥7 days)
5. ✅ Test database connectivity

**Expected output:**
```
================================================
PITR Status Verification (Phase 8.5)
================================================

✅ PITR Enabled: true
✅ Retention Period: 7 days
✅ Latest Backup: 2026-02-11 00:00:00 UTC (11 hours ago)
✅ WAL Archiving: healthy
✅ Database Connectivity: OK

================================================
✅ ALL CHECKS PASSED
================================================
```

### Manual Recovery Testing (Monthly)

**Test Procedure:**

1. **Create Staging Project**
   - Duplicate production database to staging
   - Restore to 24 hours ago

2. **Perform Test Operations**
   - Query tables (verify data integrity)
   - Run integration tests
   - Measure recovery time

3. **Document Results**
   - Actual RTO (compare to <30min target)
   - Data integrity status
   - Any issues encountered

4. **Cleanup**
   - Delete staging project (avoid costs)

**Recommended Schedule:**
- **Weekly:** Run automated verification script
- **Monthly:** Full recovery test to staging
- **Quarterly:** Disaster recovery drill with team

---

## Troubleshooting

### Issue 1: PITR Grayed Out / Disabled

**Symptoms:**
- "Point-in-Time Recovery" button disabled in dashboard
- Message: "Upgrade to Pro plan to enable PITR"

**Solutions:**
1. **Verify Supabase Plan:**
   - Go to **Settings** → **Billing**
   - Confirm on **Pro plan** or higher
   - PITR not available on Free tier

2. **Check Retention Window:**
   - PITR only works within retention period (7 days)
   - Cannot restore data older than 7 days

3. **Contact Supabase Support:**
   - If on Pro plan but PITR disabled
   - May be temporary service issue

---

### Issue 2: Recovery Takes Longer Than Expected

**Symptoms:**
- Recovery time >30 minutes
- Stuck at "Restoring..." for >1 hour

**Root Causes:**
- Large database size (>10 GB)
- High transaction volume at recovery point
- Concurrent long-running queries

**Solutions:**
1. **Be Patient:**
   - Large databases (>10 GB) may take 30-60 minutes
   - Don't cancel mid-recovery (causes corruption)

2. **Check Supabase Status:**
   - Visit [Supabase Status](https://status.supabase.com)
   - Verify no ongoing incidents

3. **Contact Support:**
   - If stuck >2 hours: [Supabase Support](https://supabase.com/support)
   - Provide project ID and recovery timestamp

---

### Issue 3: Data Still Missing After Recovery

**Symptoms:**
- Recovery completes successfully
- Expected data still missing

**Root Causes:**
- Recovery point chosen was **after** deletion occurred
- Data was never committed (transaction rolled back)
- Soft-delete removed rows (check `trash` table)

**Solutions:**
1. **Verify Recovery Timestamp:**
   ```sql
   SELECT NOW();  -- Should match your chosen time
   ```

2. **Check Deletion Timestamp:**
   - Look at application logs
   - Find exact time of deletion
   - Re-run PITR with earlier timestamp

3. **Check Soft-Delete:**
   ```sql
   SELECT * FROM trash WHERE entity_id = 'missing-id';
   ```

---

### Issue 4: Connection Errors During Recovery

**Symptoms:**
- Frontend shows "Database connection failed"
- Backend logs show `FATAL: database is not accepting connections`

**Expected Behavior:**
- Database is **read-only** during PITR restore
- All write operations fail
- Restore typically takes 10-30 minutes

**Solutions:**
1. **Wait for Completion:**
   - This is normal during PITR
   - Database will automatically reconnect when done

2. **Enable Maintenance Mode (Recommended):**
   ```bash
   # Before initiating PITR:
   # 1. Put website in maintenance mode
   # 2. Notify users of downtime
   # 3. Start PITR restore
   # 4. Monitor progress
   # 5. Remove maintenance mode after verification
   ```

3. **Use Staging for Testing:**
   - Restore to staging first
   - Verify recovery works
   - Then restore production

---

## Disaster Scenarios

### Scenario A: Accidental Table DROP

**Impact:** Critical - entire table gone  
**Recovery:** PITR (full database restore)  
**RTO:** 30 minutes  
**RPO:** 0-5 minutes

**Response:**
1. Immediately notify team (don't panic!)
2. Identify when DROP occurred (check logs)
3. Initiate PITR to 5 minutes before DROP
4. Follow [Recovery Procedure](#scenario-1-point-in-time-recovery-full-database)

---

### Scenario B: Ransomware / Data Corruption

**Impact:** Critical - database compromised  
**Recovery:** PITR to clean state  
**RTO:** 30-60 minutes  
**RPO:** Variable (depends on detection time)

**Response:**
1. **Isolate System:**
   - Revoke all API keys
   - Change database password
   - Block suspicious IP addresses

2. **Identify Clean State:**
   - Find last known good timestamp
   - Review audit logs for suspicious activity

3. **Restore:**
   - PITR to clean state
   - Re-run migrations if needed

4. **Security Audit:**
   - Investigate breach vector
   - Apply security patches
   - Rotate all credentials

---

### Scenario C: Failed Migration

**Impact:** Medium - data corruption from bad migration  
**Recovery:** PITR then re-run fixed migration  
**RTO:** 15-30 minutes  
**RPO:** 0 (exact rollback)

**Response:**
1. Stop application (prevent further corruption)
2. PITR to timestamp **before** migration started
3. Fix migration script
4. Test in staging environment
5. Re-run migration on production
6. Resume application

---

### Scenario D: Hardware Failure (Supabase Outage)

**Impact:** Critical - database unavailable  
**Recovery:** Automatic failover (by Supabase)  
**RTO:** 1-5 minutes (automatic)  
**RPO:** 0 (real-time replication)

**Response:**
1. **Automatic Failover:**
   - Supabase automatically fails over to standby replica
   - No manual intervention needed
   - Connection string stays the same

2. **Monitor Status:**
   - Check [Supabase Status](https://status.supabase.com)
   - Monitor application logs

3. **Incident Report:**
   - Document outage duration
   - Verify no data loss
   - Contact Supabase support if needed

---

## Best Practices

### Do's ✅

1. **Run weekly verification script**
   ```bash
   python scripts/verify_pitr_status.py
   ```

2. **Test recovery monthly**
   - Restore to staging
   - Verify data integrity
   - Measure RTO

3. **Document incidents**
   - When did it happen?
   - What was the impact?
   - How was it resolved?
   - Lessons learned?

4. **Enable maintenance mode before PITR**
   - Prevents user confusion
   - Avoids data inconsistencies
   - Communicates downtime

5. **Verify recovery point accuracy**
   - Check `NOW()` after restore
   - Query sample data
   - Run integration tests

### Don'ts ❌

1. **Don't panic!**
   - PITR can recover from most disasters
   - Follow documented procedures

2. **Don't skip verification**
   - Always verify after restore
   - Check data integrity
   - Test application functionality

3. **Don't ignore retention window**
   - 7 days for Pro plan
   - Old data (>7 days) cannot be recovered
   - Plan accordingly

4. **Don't restore to exact incident time**
   - Choose 5-10 minutes **before** incident
   - Allows margin for timing errors

5. **Don't cancel mid-recovery**
   - Let it complete fully
   - Canceling may cause corruption

---

## Monitoring & Alerts

### CloudWatch Alarms (Future Enhancement)

**Recommended Alarms:**

1. **Backup Age Alert**
   - Trigger: Latest backup >24 hours old
   - Action: Email ops team

2. **WAL Archive Failure**
   - Trigger: WAL archiving hasn't run in 1 hour
   - Action: Page on-call engineer

3. **Database Size Growth**
   - Trigger: Database size increases >50% in 24 hours
   - Action: Investigate potential issue

### Backup Size Tracking

**Normal Growth:**
- Daily growth: ~100-500 MB (typical usage)
- Sudden spike >5 GB: Investigate

**Check Current Size:**
```sql
SELECT pg_size_pretty(pg_database_size('postgres')) AS database_size;
```

---

## Recovery Checklist

### Pre-Recovery

- [ ] Identify recovery point (timestamp)
- [ ] Notify team of incoming downtime
- [ ] Enable maintenance mode on website
- [ ] Document current state (for comparison)
- [ ] Take manual export (extra safety):
  ```bash
  pg_dump -h supabase.co -U postgres > pre_recovery_backup.sql
  ```

### During Recovery

- [ ] Initiate PITR in Supabase dashboard
- [ ] Monitor progress (dashboard or email)
- [ ] Keep team updated on status
- [ ] Don't cancel mid-recovery

### Post-Recovery

- [ ] Verify recovery timestamp: `SELECT NOW();`
- [ ] Query sample data for integrity checks
- [ ] Run integration tests: `pytest tests/ -v`
- [ ] Test user-facing features (login, session, transcription)
- [ ] Disable maintenance mode
- [ ] Monitor logs for errors (1 hour)
- [ ] Document incident in postmortem
- [ ] Update runbook if procedure changed

---

## References

- [Supabase Backups Documentation](https://supabase.com/docs/guides/platform/backups)
- [PostgreSQL PITR](https://www.postgresql.org/docs/current/continuous-archiving.html)
- [Disaster Recovery Best Practices](https://supabase.com/docs/guides/platform/disaster-recovery)
- [RTO vs RPO Explained](https://www.druva.com/blog/rto-rpo-understanding-key-differences/)

---

## Appendix A: Manual Backup Export

For extra safety, create manual exports before major changes:

```bash
# Full database export
pg_dump -h wlreivmyiytittqbaius.supabase.co \
        -U postgres \
        -d postgres \
        -F c \
        -f backup_$(date +%Y%m%d_%H%M%S).dump

# Schema-only export (for version control)
pg_dump -h wlreivmyiytittqbaius.supabase.co \
        -U postgres \
        -d postgres \
        --schema-only \
        -f schema_$(date +%Y%m%d).sql

# Table-specific export
pg_dump -h wlreivmyiytittqbaius.supabase.co \
        -U postgres \
        -d postgres \
        -t users \
        -t sessions \
        -f critical_tables_$(date +%Y%m%d).sql
```

**Storage:**
- Store exports in secure location (encrypted S3 bucket)
- Retain for 30 days minimum
- Document export purpose and timestamp

---

## Appendix B: Restore from Manual Backup

If PITR fails or data older than 7 days:

```bash
# Restore full database (DANGER: overwrites existing data)
pg_restore -h wlreivmyiytittqbaius.supabase.co \
           -U postgres \
           -d postgres \
           --clean \
           --if-exists \
           backup_20260211_143000.dump

# Restore specific table
pg_restore -h wlreivmyiytittqbaius.supabase.co \
           -U postgres \
           -d postgres \
           -t users \
           backup_20260211_143000.dump

# Restore from SQL file
psql -h wlreivmyiytittqbaius.supabase.co \
     -U postgres \
     -d postgres \
     -f backup_20260211_143000.sql
```

---

**Created:** Track 8 Phase 8.5 - PITR Documentation  
**Author:** Dev Agent  
**Last Updated:** 2026-02-11  
**Version:** 1.0

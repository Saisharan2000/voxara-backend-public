# 🎯 Track 10: Founder Analytics Dashboard - Implementation Plan

**Status:** ✅ Ready to Implement  
**Design Approved:** February 13, 2026  
**Estimated Duration:** 4.5 days  
**Target Completion:** February 18, 2026

---

## 📋 Design Decisions Summary

### **1. Analytics Scope** ✅  
**User Engagement Metrics:**
- Total users, active users (7d/30d), new users today
- Total transcripts/knowledge nodes, daily creation counts
- Average transcripts/nodes per user

**System Health Metrics:**
- Total storage (S3), API error rate (24h), DB query latency (P95)

**Deferred to Track 11:**
- Revenue, subscriptions, credit usage, churn rate

### **2. Real-Time Approach** ✅  
**HTTP Polling (No WebSocket for MVP):**
- Live metrics: 60s cache
- Hourly aggregations: 15min refresh
- Daily aggregations: Midnight UTC cron job

### **3. Data Architecture** ✅  
**Dedicated Analytics Table:**
```sql
analytics_daily_snapshots (
    snapshot_date DATE PRIMARY KEY,
    total_users, active_users_7d, active_users_30d,
    total_transcripts, total_knowledge_nodes,
    total_storage_gb, api_error_rate_24h,
    created_at
)
```

**Why not materialized views:** 
- Need historical snapshots for time-series
- Simpler queries
- Can backfill data later

### **4. Authorization** ✅  
**Role-Based Access Control:**
- Add `role` column to `users` table ('user', 'admin', 'founder')
- RLS policy on analytics tables
- Middleware: `@require_founder` decorator
- Set founder email in migration

---

## 🏗️ Implementation Phases

### **Phase 10.1: Analytics Schema** (1.5 days)

#### **Migration 017: Analytics Snapshots Table**
**File:** `backend_v2/migrations/017_analytics_snapshots.sql`

```sql
CREATE TABLE analytics_daily_snapshots (
    snapshot_date DATE PRIMARY KEY,
    
    -- User metrics
    total_users INTEGER NOT NULL,
    active_users_7d INTEGER NOT NULL,
    active_users_30d INTEGER NOT NULL,
    new_users_today INTEGER NOT NULL,
    
    -- Content metrics
    total_transcripts INTEGER NOT NULL,
    total_knowledge_nodes INTEGER NOT NULL,
    transcripts_created_today INTEGER NOT NULL,
    knowledge_nodes_created_today INTEGER NOT NULL,
    
    -- System metrics
    total_storage_gb DECIMAL(10,2),
    api_error_rate_24h DECIMAL(5,2),
    
    -- Metadata
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_analytics_snapshots_date 
ON analytics_daily_snapshots(snapshot_date DESC);
```

#### **Migration 018: User Roles**
**File:** `backend_v2/migrations/018_user_roles.sql`

```sql
ALTER TABLE users 
ADD COLUMN role VARCHAR(20) DEFAULT 'user'
CHECK (role IN ('user', 'admin', 'founder'));

-- Set founder user (UPDATE WITH YOUR EMAIL)
UPDATE users 
SET role = 'founder' 
WHERE email = 'your-email@example.com';

-- RLS policy
CREATE POLICY analytics_founder_only 
ON analytics_daily_snapshots
FOR SELECT 
USING (
    EXISTS (
        SELECT 1 FROM users 
        WHERE users.id = auth.uid() 
        AND users.role IN ('founder', 'admin')
    )
);
```

#### **Daily Aggregator Job**
**File:** `backend_v2/core/jobs/analytics_aggregator.py`

```python
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from datetime import date, timedelta
from core.database import get_db

scheduler = AsyncIOScheduler()

@scheduler.scheduled_job('cron', hour=0, minute=5)  # 12:05 AM UTC
async def aggregate_daily_analytics():
    """Run daily analytics aggregation."""
    db = await get_db()
    today = date.today()
    
    # Query source tables
    total_users = await db.count("users")
    active_7d = await db.count("users WHERE last_login > NOW() - INTERVAL '7 days'")
    active_30d = await db.count("users WHERE last_login > NOW() - INTERVAL '30 days'")
    new_today = await db.count("users WHERE DATE(created_at) = CURRENT_DATE")
    
    total_transcripts = await db.count("transcripts")
    total_knowledge_nodes = await db.count("knowledge_graph_nodes")
    transcripts_today = await db.count("transcripts WHERE DATE(created_at) = CURRENT_DATE")
    nodes_today = await db.count("knowledge_graph_nodes WHERE DATE(created_at) = CURRENT_DATE")
    
    # System metrics (placeholder - implement in Phase 10.2)
    total_storage_gb = 0.0  # Query S3 API
    api_error_rate = 0.0    # Query error logs
    
    # Insert snapshot
    await db.insert("analytics_daily_snapshots", {
        "snapshot_date": today,
        "total_users": total_users,
        "active_users_7d": active_7d,
        "active_users_30d": active_30d,
        "new_users_today": new_today,
        "total_transcripts": total_transcripts,
        "total_knowledge_nodes": total_knowledge_nodes,
        "transcripts_created_today": transcripts_today,
        "knowledge_nodes_created_today": nodes_today,
        "total_storage_gb": total_storage_gb,
        "api_error_rate_24h": api_error_rate,
    })
```

#### **Tests**
**File:** `backend_v2/tests/test_analytics_aggregator.py`

- Test daily aggregation runs successfully
- Test counts match source tables
- Test duplicate snapshot handling (ON CONFLICT)
- Test historical backfill

---

### **Phase 10.2: Dashboard API** (1.5 days)

#### **Analytics Router**
**File:** `backend_v2/api/routes/analytics.py`

```python
from fastapi import APIRouter, Depends, HTTPException, Query
from typing import List, Literal
from datetime import date, timedelta
from core.middleware.auth import require_founder

router = APIRouter(prefix="/analytics", tags=["Analytics"])

@router.get("/summary")
async def get_analytics_summary(
    user = Depends(require_founder)
):
    """Get KPI card summary (latest snapshot)."""
    # Query latest snapshot from analytics_daily_snapshots
    # Return: total_users, active_users_7d, total_transcripts, total_knowledge_nodes
    pass

@router.get("/time-series")
async def get_time_series(
    metric: Literal["active_users_7d", "active_users_30d", "transcripts", "knowledge_nodes"],
    range: Literal["last_7_days", "last_30_days", "last_90_days"] = "last_30_days",
    user = Depends(require_founder)
):
    """Get time-series data for charts."""
    # Query analytics_daily_snapshots for date range
    # Return: [{date, value}, {date, value}, ...]
    pass

@router.get("/top-users")
async def get_top_users(
    limit: int = Query(10, le=10),
    user = Depends(require_founder)
):
    """Get top 10 users by transcript count."""
    # Query users + transcripts with JOIN
    # Return: [{user_id, email, transcript_count}, ...]
    pass

@router.get("/system-health")
async def get_system_health(
    user = Depends(require_founder)
):
    """Get system health metrics."""
    # Query latest snapshot + live metrics
    # Return: storage_gb, error_rate_24h, query_latency_p95
    pass
```

#### **Middleware**
**File:** `backend_v2/core/middleware/auth.py`

```python
async def require_founder(request: Request):
    """Require user to have 'founder' or 'admin' role."""
    user = await get_current_user(request)
    if user.role not in ['founder', 'admin']:
        raise HTTPException(
            status_code=403, 
            detail="Founder access required"
        )
    return user
```

#### **Pydantic Models**
**File:** `backend_v2/models/analytics.py`

```python
from pydantic import BaseModel
from datetime import date
from typing import List

class AnalyticsSummary(BaseModel):
    total_users: int
    active_users_7d: int
    active_users_30d: int
    total_transcripts: int
    total_knowledge_nodes: int

class TimeSeriesPoint(BaseModel):
    date: date
    value: int

class TopUser(BaseModel):
    user_id: str
    email: str
    transcript_count: int
    
class SystemHealth(BaseModel):
    total_storage_gb: float
    api_error_rate_24h: float
    query_latency_p95_ms: float
```

#### **Tests**
**Files:** 
- `tests/test_analytics_api.py` - API endpoint tests
- `tests/test_analytics_auth.py` - Authorization tests

**Test cases:**
- ✅ Founder can access all endpoints
- ❌ Regular user gets 403
- ✅ Time-series returns correct date range
- ✅ Top users query performance (<100ms)
- ✅ Cache headers set correctly (60s for live, 5min for summary)

---

### **Phase 10.3: Live Metrics (Optional)** (1 day)

#### **Live Endpoint**
**File:** `backend_v2/api/routes/analytics.py`

```python
@router.get("/live")
@cache(expire=60)  # 60-second cache
async def get_live_metrics(
    user = Depends(require_founder)
):
    """Get near-real-time metrics (active sessions, users online now)."""
    # Query active sessions from last 5 minutes
    # Return: active_sessions_count, users_online_now
    pass
```

**Defer:** WebSocket implementation to Track 12

---

### **Phase 10.4: Testing & Validation** (0.5 days)

#### **Integration Tests**
**File:** `tests/test_analytics_integration.py`

```python
async def test_end_to_end_analytics_flow():
    """Test full analytics pipeline."""
    # 1. Create test users, transcripts, knowledge nodes
    # 2. Run daily aggregation
    # 3. Query /analytics/summary
    # 4. Verify counts match
    pass

async def test_time_series_chart_data():
    """Test time-series endpoint returns chart-ready data."""
    # 1. Create 30 days of snapshots
    # 2. Query /analytics/time-series?range=last_30_days
    # 3. Verify 30 data points returned
    pass
```

#### **Manual Verification**
- [ ] Run aggregation job manually
- [ ] Check Supabase for inserted snapshot
- [ ] Query all API endpoints via Swagger UI
- [ ] Verify founder role enforcement
- [ ] Test with real production data

---

## 📊 Database Schema

### **New Tables**

```sql
-- analytics_daily_snapshots (Track 10.1)
CREATE TABLE analytics_daily_snapshots (
    snapshot_date DATE PRIMARY KEY,
    total_users INTEGER NOT NULL,
    active_users_7d INTEGER NOT NULL,
    active_users_30d INTEGER NOT NULL,
    new_users_today INTEGER NOT NULL,
    total_transcripts INTEGER NOT NULL,
    total_knowledge_nodes INTEGER NOT NULL,
    transcripts_created_today INTEGER NOT NULL,
    knowledge_nodes_created_today INTEGER NOT NULL,
    total_storage_gb DECIMAL(10,2),
    api_error_rate_24h DECIMAL(5,2),
    created_at TIMESTAMPTZ DEFAULT NOW()
);
```

### **Modified Tables**

```sql
-- users (add role column)
ALTER TABLE users ADD COLUMN role VARCHAR(20) DEFAULT 'user';
```

---

## 🔐 Authorization Flow

```mermaid
graph LR
    A[Client Request] --> B{Auth Header?}
    B -->|No| C[401 Unauthorized]
    B -->|Yes| D[Decode JWT]
    D --> E{User Role?}
    E -->|user| F[403 Forbidden]
    E -->|admin/founder| G[Allow Access]
    G --> H[Query Analytics]
```

---

## 📈 Performance Targets

| Metric | Target | Measurement |
|--------|--------|-------------|
| `/analytics/summary` | <200ms | P95 latency |
| `/analytics/time-series` | <300ms | P95 latency |
| `/analytics/top-users` | <100ms | P95 latency |
| Daily aggregation job | <10s | Total execution time |
| Cache hit rate | >80% | For summary endpoint |

---

## ✅ Deliverables Checklist

### **Phase 10.1: Schema**
- [ ] Migration 017: `analytics_daily_snapshots` table
- [ ] Migration 018: `role` column on `users`
- [ ] `analytics_aggregator.py` daily cron job
- [ ] Tests: `test_analytics_aggregator.py`
- [ ] Documentation: Schema diagram

### **Phase 10.2: API**
- [ ] Router: `api/routes/analytics.py`
- [ ] Middleware: `require_founder` decorator
- [ ] Models: `models/analytics.py`
- [ ] Tests: `test_analytics_api.py`, `test_analytics_auth.py`
- [ ] Swagger docs generated

### **Phase 10.3: Live Metrics (Optional)**
- [ ] `/analytics/live` endpoint with 60s cache
- [ ] Tests: Live metrics accuracy

### **Phase 10.4: Testing**
- [ ] Integration test: End-to-end flow
- [ ] Performance tests: All endpoints <300ms
- [ ] Manual verification with production data
- [ ] Create TRACK10_INTEGRATION_TEST_REPORT.md

---

## 🚀 Deployment Steps

### **1. Run Migrations**
```bash
# Apply migrations to staging
supabase migration up

# Verify tables created
psql -c "SELECT * FROM analytics_daily_snapshots LIMIT 1;"
```

### **2. Set Founder Role**
```sql
UPDATE users 
SET role = 'founder' 
WHERE email = 'your-email@voicenotesai.com';
```

### **3. Start Scheduler**
```python
# In main.py
from core.jobs.analytics_aggregator import scheduler

@app.on_event("startup")
async def startup():
    scheduler.start()
```

### **4. Manual Aggregation (First Run)**
```bash
# Backfill last 7 days
python scripts/backfill_analytics.py --days=7
```

### **5. Verify**
```bash
# Check snapshot exists
curl -H "Authorization: Bearer $TOKEN" \
  http://localhost:8000/analytics/summary
```

---

## 📚 Reference Documents

- **TRACK9_INTEGRATION_TEST_REPORT.md** - Knowledge graph system (dependency)
- **LLM_CONFIGURATION_GUIDE.md** - LLM setup (not directly used in Track 10)
- **SLICE15_COMPLETE.md** - Database schema baseline

---

## 🎯 Success Criteria

✅ **Phase 10.1 Complete When:**
- Migrations applied successfully
- Daily aggregation job runs without errors
- First snapshot inserted into `analytics_daily_snapshots`

✅ **Phase 10.2 Complete When:**
- All 4 API endpoints implemented
- Authorization working (403 for non-founders)
- All tests passing (target: 90%+ coverage)

✅ **Track 10 Complete When:**
- All phases complete
- Performance targets met (<300ms P95)
- Integration test report created
- Manual verification passed

---

**Status:** ✅ **READY TO BEGIN - Starting Phase 10.1 Now**

**Next Steps:**
1. Create migration 017 (analytics_daily_snapshots)
2. Create migration 018 (user_roles)
3. Implement analytics_aggregator.py
4. Write tests
5. Run migrations on local/staging

**Estimated Time to Phase 10.1 Complete:** 1.5 days  
**Estimated Time to Track 10 Complete:** 4.5 days

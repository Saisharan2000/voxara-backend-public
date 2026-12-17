"""
Tests for Analytics Aggregator Job

Tests daily analytics aggregation, backfill, and snapshot retrieval.
Part of Track 10: Founder Analytics Dashboard - Phase 10.1
"""

import pytest
import asyncio
from datetime import date, timedelta
from decimal import Decimal

from core.jobs.analytics_aggregator import (
    aggregate_daily_analytics,
    backfill_analytics,
    get_latest_snapshot,
)
from core.database.connection import get_supabase_client


@pytest.fixture
async def clean_analytics_snapshots():
    """Clean analytics_daily_snapshots table before and after tests."""
    db = get_supabase_client(use_service_role=True)
    
    # Clean before test
    db.table("analytics_daily_snapshots").delete().neq("snapshot_date", "1900-01-01").execute()
    
    yield
    
    # Clean after test
    db.table("analytics_daily_snapshots").delete().neq("snapshot_date", "1900-01-01").execute()


@pytest.fixture  
async def sample_users(db_session):
    """Create sample users for testing."""
    db = get_supabase_client(use_service_role=True)
    
    # Create 5 test users
    users = []
    for i in range(5):
        user_data = {
            "supabase_user_id": f"test-user-{i}-{date.today().isoformat()}",
            "email": f"test{i}@analytics.test",
            "full_name": f"Test User {i}",
            "last_login_at": (date.today() - timedelta(days=i)).isoformat(),
        }
        response = db.table("users").insert(user_data).execute()
        users.append(response.data[0])
    
    yield users
    
    # Cleanup
    for user in users:
        db.table("users").delete().eq("id", user["id"]).execute()


@pytest.fixture
async def sample_transcripts(sample_users):
    """Create sample transcripts for testing."""
    db = get_supabase_client(use_service_role=True)
    
    transcripts = []
    for i, user in enumerate(sample_users[:3]):  # First 3 users have transcripts
        transcript_data = {
            "user_id": user["id"],
            "session_id": None,  # Optional
            "text": f"Test transcript {i}",
            "audio_duration_seconds": 60.0,
            "audio_file_size_bytes": 1024,
        }
        response = db.table("transcripts").insert(transcript_data).execute()
        transcripts.append(response.data[0])
    
    yield transcripts
    
    # Cleanup
    for transcript in transcripts:
        db.table("transcripts").delete().eq("id", transcript["id"]).execute()


@pytest.mark.asyncio
class TestAnalyticsAggregator:
    """Test suite for analytics aggregation job."""
    
    async def test_aggregate_daily_analytics_creates_snapshot(
        self, 
        clean_analytics_snapshots,
        sample_users,
        sample_transcripts
    ):
        """Test that daily aggregation creates a snapshot."""
        today = date.today()
        
        # Run aggregation
        metrics = await aggregate_daily_analytics(today)
        
        # Verify snapshot was created
        assert metrics is not None
        assert metrics["snapshot_date"] == today.isoformat()
        assert metrics["total_users"] >= 5  # At least our test users
        assert metrics["total_transcripts"] >= 3  # At least our test transcripts
        
        # Verify snapshot exists in database
        db = get_supabase_client(use_service_role=True)
        response = db.table("analytics_daily_snapshots").select("*").eq(
            "snapshot_date", today.isoformat()
        ).execute()
        
        assert len(response.data) == 1
        snapshot = response.data[0]
        assert snapshot["total_users"] >= 5
        assert snapshot["total_transcripts"] >= 3
    
    async def test_aggregate_calculates_active_users_correctly(
        self,
        clean_analytics_snapshots,
        sample_users
    ):
        """Test that active users are calculated correctly."""
        # sample_users fixture creates users with login dates:
        # User 0: today
        # User 1: yesterday  
        # User 2: 2 days ago
        # User 3: 3 days ago
        # User 4: 4 days ago
        
        today = date.today()
        metrics = await aggregate_daily_analytics(today)
        
        # All 5 users logged in within last 7 days
        assert metrics["active_users_7d"] >= 5
        
        # All 5 users logged in within last 30 days
        assert metrics["active_users_30d"] >= 5
    
    async def test_aggregate_counts_new_users_today(
        self,
        clean_analytics_snapshots,
        sample_users
    ):
        """Test that new users created today are counted."""
        today = date.today()
        
        # All sample users were created today
        metrics = await aggregate_daily_analytics(today)
        
        # Should count at least our test users
        assert metrics["new_users_today"] >= 5
    
    async def test_aggregate_handles_no_data_gracefully(
        self,
        clean_analytics_snapshots
    ):
        """Test aggregation works even with empty tables."""
        # Run aggregation on a fresh database (or at least without test data)
        today = date.today()
        
        metrics = await aggregate_daily_analytics(today)
        
        # Should return 0 counts, not error
        assert metrics["total_users"] >= 0
        assert metrics["total_transcripts"] >= 0
        assert metrics["total_knowledge_nodes"] >= 0
        assert metrics["new_users_today"] >= 0
    
    async def test_aggregate_upserts_existing_snapshot(
        self,
        clean_analytics_snapshots,
        sample_users
    ):
        """Test that running aggregation twice updates existing snapshot."""
        today = date.today()
        db = get_supabase_client(use_service_role=True)
        
        # Run aggregation first time
        metrics1 = await aggregate_daily_analytics(today)
        
        # Check snapshot count
        response1 = db.table("analytics_daily_snapshots").select(
            "id", count="exact"
        ).eq("snapshot_date", today.isoformat()).execute()
        assert response1.count == 1
        
        # Run aggregation second time
        metrics2 = await aggregate_daily_analytics(today)
        
        # Should still be only 1 snapshot (upserted, not duplicated)
        response2 = db.table("analytics_daily_snapshots").select(
            "id", count="exact"
        ).eq("snapshot_date", today.isoformat()).execute()
        assert response2.count == 1
        
        # Metrics should match (same data)
        assert metrics1["total_users"] == metrics2["total_users"]
    
    async def test_aggregate_system_metrics_default_to_zero(
        self,
        clean_analytics_snapshots
    ):
        """Test that system metrics default to 0.0 (placeholder for Phase 10.2)."""
        today = date.today()
        
        metrics = await aggregate_daily_analytics(today)
        
        # Phase 10.1: System metrics are placeholders
        assert metrics["total_storage_gb"] == 0.0
        assert metrics["api_error_rate_24h"] == 0.0
        assert metrics["avg_query_latency_ms"] == 0.0
    
    async def test_get_latest_snapshot_returns_most_recent(
        self,
        clean_analytics_snapshots
    ):
        """Test that get_latest_snapshot returns the most recent snapshot."""
        db = get_supabase_client(use_service_role=True)
        
        # Create 3 snapshots for different dates
        dates = [
            date.today() - timedelta(days=2),
            date.today() - timedelta(days=1),
            date.today(),
        ]
        
        for snapshot_date in dates:
            await aggregate_daily_analytics(snapshot_date)
        
        # Get latest snapshot
        latest = get_latest_snapshot()
        
        assert latest is not None
        assert latest["snapshot_date"] == date.today().isoformat()
    
    async def test_get_latest_snapshot_returns_none_when_empty(
        self,
        clean_analytics_snapshots
    ):
        """Test that get_latest_snapshot returns None when no snapshots exist."""
        latest = get_latest_snapshot()
        
        # Should return None (table is empty)
        assert latest is None


@pytest.mark.asyncio
class TestAnalyticsBackfill:
    """Test suite for analytics backfill functionality."""
    
    async def test_backfill_creates_multiple_snapshots(
        self,
        clean_analytics_snapshots,
        sample_users
    ):
        """Test that backfill creates snapshots for multiple days."""
        # Backfill last 7 days
        await backfill_analytics(days=7)
        
        # Verify 7 snapshots were created
        db = get_supabase_client(use_service_role=True)
        response = db.table("analytics_daily_snapshots").select(
            "snapshot_date", count="exact"
        ).execute()
        
        assert response.count >= 7
    
    async def test_backfill_handles_partial_failures(
        self,
        clean_analytics_snapshots
    ):
        """Test that backfill continues even if one day fails."""
        # This test is more of a smoke test - backfill should not crash
        # even if some days fail
        
        try:
            await backfill_analytics(days=3)
        except Exception as e:
            pytest.fail(f"Backfill should not raise exceptions: {e}")


@pytest.mark.asyncio  
class TestAnalyticsPerformance:
    """Test suite for analytics aggregation performance."""
    
    async def test_aggregation_completes_within_time_limit(
        self,
        clean_analytics_snapshots,
        sample_users,
        sample_transcripts
    ):
        """Test that aggregation completes within 10 seconds."""
        import time
        
        start_time = time.time()
        await aggregate_daily_analytics(date.today())
        end_time = time.time()
        
        duration = end_time - start_time
        
        # Should complete within 10 seconds (target from spec)
        assert duration < 10.0, f"Aggregation took {duration:.2f}s (target: <10s)"
    
    async def test_get_latest_snapshot_is_fast(
        self,
        clean_analytics_snapshots
    ):
        """Test that retrieving latest snapshot is fast (<100ms)."""
        import time
        
        # Create a snapshot first
        await aggregate_daily_analytics(date.today())
        
        # Measure retrieval time
        start_time = time.time()
        get_latest_snapshot()
        end_time = time.time()
        
        duration_ms = (end_time - start_time) * 1000
        
        # Should complete within 100ms (target from spec)
        assert duration_ms < 100.0, f"Retrieval took {duration_ms:.2f}ms (target: <100ms)"


if __name__ == "__main__":
    """
    Run tests manually.
    
    Usage:
        pytest tests/test_analytics_aggregator.py -v
    """
    pytest.main([__file__, "-v", "--tb=short"])

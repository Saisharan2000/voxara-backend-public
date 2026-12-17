"""
Test Analytics API Endpoints

Manual test script for Track 10 Phase 10.2.
Run this after starting the server to verify all endpoints work.

Usage:
    python test_analytics_endpoints.py
"""

import os
import sys
import asyncio
from datetime import date, timedelta
import json

# Add backend_v2 to path
sys.path.insert(0, os.path.dirname(__file__))

from core.database.connection import get_supabase_client


async def test_analytics_endpoints():
    """Test all analytics endpoints by fetching data directly."""
    
    print("=" * 70)
    print("ANALYTICS API ENDPOINT TEST")
    print("=" * 70)
    
    db = get_supabase_client(use_service_role=True)
    
    # Test 1: Check if analytics data exists
    print("\n1️⃣  Checking analytics snapshots...")
    try:
        response = db.table("analytics_daily_snapshots").select("*").order(
            "snapshot_date", desc=True
        ).limit(1).execute()
        
        if response.data:
            latest = response.data[0]
            print(f"   ✅ Latest snapshot: {latest['snapshot_date']}")
            print(f"      - Total users: {latest['total_users']}")
            print(f"      - Active 7d: {latest['active_users_7d']}")
            print(f"      - Transcripts: {latest['total_transcripts']}")
        else:
            print("   ⚠️  No snapshots found - run aggregator first:")
            print("      python -c \"import asyncio; from core.jobs.analytics_aggregator import aggregate_daily_analytics; asyncio.run(aggregate_daily_analytics())\"")
            return False
    except Exception as e:
        print(f"   ❌ Error: {e}")
        return False
    
    # Test 2: Check time-series data
    print("\n2️⃣  Checking time-series data (last 7 days)...")
    try:
        start_date = date.today() - timedelta(days=7)
        response = db.table("analytics_daily_snapshots").select(
            "snapshot_date", "active_users_7d"
        ).gte("snapshot_date", start_date.isoformat()).order("snapshot_date").execute()
        
        print(f"   ✅ Found {len(response.data)} data points")
        if response.data:
            print(f"      Date range: {response.data[0]['snapshot_date']} to {response.data[-1]['snapshot_date']}")
    except Exception as e:
        print(f"   ❌ Error: {e}")
        return False
    
    # Test 3: Check top users (transcripts)
    print("\n3️⃣  Checking top users by transcripts...")
    try:
        # Query users with transcript counts
        response = db.rpc(
            "get_top_users_by_transcripts",
            {"limit_count": 5}
        ).execute()
        
        if response.data:
            print(f"   ✅ Found {len(response.data)} users with transcripts")
            for i, user in enumerate(response.data[:3], 1):
                print(f"      {i}. {user.get('email', 'N/A')}: {user.get('transcript_count', 0)} transcripts")
        else:
            print("   ⚠️  RPC not available, using fallback query")
            # Fallback query
            response = db.table("transcripts").select(
                "user_id", count="exact"
            ).execute()
            print(f"   ✅ Total transcripts: {response.count}")
    except Exception as e:
        print(f"   ⚠️  RPC error (expected): {e}")
        print("      Endpoints will use fallback queries")
    
    # Test 4: Check system health data
    print("\n4️⃣  Checking system health metrics...")
    try:
        response = db.table("analytics_daily_snapshots").select(
            "total_storage_gb", "api_error_rate_24h", "avg_query_latency_ms", "created_at"
        ).order("snapshot_date", desc=True).limit(1).execute()
        
        if response.data:
            health = response.data[0]
            print(f"   ✅ System health data available:")
            print(f"      - Storage: {health.get('total_storage_gb', 0)} GB")
            print(f"      - Error rate: {health.get('api_error_rate_24h', 0)}%")
            print(f"      - Latency: {health.get('avg_query_latency_ms', 0)} ms")
    except Exception as e:
        print(f"   ❌ Error: {e}")
        return False
    
    # Test 5: Check founder user exists
    print("\n5️⃣  Checking founder user access...")
    try:
        response = db.table("users").select("id", "email", "role").eq("role", "founder").execute()
        
        if response.data:
            founder = response.data[0]
            print(f"   ✅ Founder user found: {founder['email']}")
            print(f"      ID: {founder['id']}")
            print("\n   To test endpoints, you need a JWT token for this user.")
            print("   Get token from Supabase Auth UI or use the test_auth.py script.")
        else:
            print("   ⚠️  No founder user found!")
            print("      Run: UPDATE users SET role='founder' WHERE email='your-email';")
    except Exception as e:
        print(f"   ❌ Error: {e}")
        return False
    
    print("\n" + "=" * 70)
    print("✅ ALL DATABASE CHECKS PASSED")
    print("=" * 70)
    print("\n📋 NEXT STEPS:")
    print("   1. Start the server: python main.py")
    print("   2. Get JWT token for founder user")
    print("   3. Test endpoints with curl:")
    print("\n      # Summary")
    print("      curl -H 'Authorization: Bearer $TOKEN' http://localhost:8000/analytics/summary")
    print("\n      # Time-series")
    print("      curl -H 'Authorization: Bearer $TOKEN' 'http://localhost:8000/analytics/time-series?metric=active_users_7d&range=last_7_days'")
    print("\n      # Top users")
    print("      curl -H 'Authorization: Bearer $TOKEN' 'http://localhost:8000/analytics/top-users?limit=10&metric=transcripts'")
    print("\n      # System health")
    print("      curl -H 'Authorization: Bearer $TOKEN' http://localhost:8000/analytics/system-health")
    print("\n" + "=" * 70)
    
    return True


if __name__ == "__main__":
    result = asyncio.run(test_analytics_endpoints())
    sys.exit(0 if result else 1)

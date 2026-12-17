"""
Test Analytics Endpoints with HTTP Requests

Tests analytics API endpoints to verify they're working correctly.
Run this while the server is running.

Usage:
    python test_analytics_http.py
"""

import requests
import sys

BASE_URL = "http://localhost:8000"

def test_health():
    """Test health endpoint (no auth required)."""
    print("\n🏥 Testing health endpoint...")
    try:
        response = requests.get(f"{BASE_URL}/health", timeout=5)
        if response.status_code == 200:
            print(f"   ✅ Health check passed: {response.json()}")
            return True
        else:
            print(f"   ❌ Health check failed: {response.status_code}")
            return False
    except Exception as e:
        print(f"   ❌ Error: {e}")
        print("   Is the server running? (python main.py)")
        return False


def test_analytics_endpoints(token=None):
    """Test analytics endpoints."""
    
    if not token:
        print("\n⚠️  No JWT token provided. Analytics endpoints require authentication.")
        print("\nTo get a JWT token:")
        print("   1. Go to Supabase Dashboard > Authentication > Users")
        print("   2. Click on the founder user (credit_test_*@example.com)")
        print("   3. Copy the JWT token")
        print("   4. Run: python test_analytics_http.py YOUR_TOKEN_HERE")
        return False
    
    headers = {"Authorization": f"Bearer {token}"}
    
    # Test 1: Summary endpoint
    print("\n1️⃣  Testing /analytics/summary...")
    try:
        response = requests.get(f"{BASE_URL}/analytics/summary", headers=headers, timeout=15)
        if response.status_code == 200:
            data = response.json()
            print(f"   ✅ Summary: {data.get('total_users')} users, {data.get('total_transcripts')} transcripts")
        elif response.status_code == 403:
            print(f"   ❌ Forbidden (403): User doesn't have founder/admin role")
        elif response.status_code == 401:
            print(f"   ❌ Unauthorized (401): Invalid or expired token")
        else:
            print(f"   ❌ Error {response.status_code}: {response.text}")
    except Exception as e:
        print(f"   ❌ Error: {e}")
    
    # Test 2: Time-series endpoint
    print("\n2️⃣  Testing /analytics/time-series...")
    try:
        params = {"metric": "active_users_7d", "range": "last_7_days"}
        response = requests.get(f"{BASE_URL}/analytics/time-series", headers=headers, params=params, timeout=15)
        if response.status_code == 200:
            data = response.json()
            print(f"   ✅ Time-series: {len(data.get('data', []))} data points")
        else:
            print(f"   ❌ Error {response.status_code}: {response.text}")
    except Exception as e:
        print(f"   ❌ Error: {e}")
    
    # Test 3: Top users endpoint
    print("\n3️⃣  Testing /analytics/top-users...")
    try:
        params = {"limit": 5, "metric": "transcripts"}
        response = requests.get(f"{BASE_URL}/analytics/top-users", headers=headers, params=params, timeout=15)
        if response.status_code == 200:
            data = response.json()
            print(f"   ✅ Top users: {len(data)} users returned")
            if data:
                print(f"      Top: {data[0].get('email')} with {data[0].get('transcript_count')} transcripts")
        else:
            print(f"   ❌ Error {response.status_code}: {response.text}")
    except Exception as e:
        print(f"   ❌ Error: {e}")
    
    # Test 4: System health endpoint
    print("\n4️⃣  Testing /analytics/system-health...")
    try:
        response = requests.get(f"{BASE_URL}/analytics/system-health", headers=headers, timeout=15)
        if response.status_code == 200:
            data = response.json()
            print(f"   ✅ System health: {data.get('total_storage_gb')} GB, {data.get('api_error_rate_24h')}% errors")
        else:
            print(f"   ❌ Error {response.status_code}: {response.text}")
    except Exception as e:
        print(f"   ❌ Error: {e}")
    
    print("\n" + "="*70)
    print("✅ Analytics endpoint testing complete!")
    print("="*70)
    
    return True


if __name__ == "__main__":
    print("="*70)
    print("ANALYTICS HTTP ENDPOINT TEST")
    print("="*70)
    
    # Test health first
    if not test_health():
        print("\n❌ Server is not running. Start it with: python main.py")
        sys.exit(1)
    
    # Get token from command line if provided
    token = sys.argv[1] if len(sys.argv) > 1 else None
    
    test_analytics_endpoints(token)

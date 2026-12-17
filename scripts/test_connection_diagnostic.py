"""
Simple test to verify Supabase connection by checking if URL is accessible.
"""

import os
import sys
from pathlib import Path

# Add backend_v2 to path
sys.path.insert(0, str(Path(__file__).parent.parent))

# Load environment variables
from dotenv import load_dotenv
load_dotenv()

print("\n" + "=" * 50)
print("🔍 SUPABASE CONNECTION DIAGNOSTIC")
print("=" * 50)

# Test 1: Check environment variables
print("\n📋 Step 1: Checking Environment Variables")
url = os.getenv("SUPABASE_URL")
anon_key = os.getenv("SUPABASE_ANON_KEY")
service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")

if url:
    print(f"✅ SUPABASE_URL found: {url}")
else:
    print("❌ SUPABASE_URL not found in .env")
    sys.exit(1)

if anon_key:
    print(f"✅ SUPABASE_ANON_KEY found: {anon_key[:50]}...")
else:
    print("❌ SUPABASE_ANON_KEY not found in .env")
    sys.exit(1)

if service_key:
    print(f"✅ SUPABASE_SERVICE_ROLE_KEY found: {service_key[:50]}...")
else:
    print("❌ SUPABASE_SERVICE_ROLE_KEY not found in .env")
    sys.exit(1)

# Test 2: Try HTTP request with requests library
print("\n🌐 Step 2: Testing HTTP Connectivity")
try:
    import requests
    response = requests.get(url, timeout=5)
    print(f"✅ HTTP request successful! Status: {response.status_code}")
except Exception as e:
    print(f"⚠️  HTTP request failed: {e}")
    print("\nThis indicates a network connectivity issue.")
    print("Possible causes:")
    print("  1. No internet connection")
    print("  2. Firewall blocking Supabase")
    print("  3. VPN/proxy issues")
    print("  4. DNS resolution failure")
    
    # Try to continue anyway
    print("\nTrying Supabase client anyway...")

# Test 3: Initialize Supabase client
print("\n🔧 Step 3: Initializing Supabase Client")
try:
    from supabase import create_client
    client = create_client(url, anon_key)
    print("✅ Supabase client created successfully")
    
    # Test 4: Try a simple query
    print("\n📊 Step 4: Testing Database Query")
    try:
        # Try to list user_profiles (will fail with auth error if table exists)
        response = client.table("user_profiles").select("*").limit(1).execute()
        print(f"✅ Database query successful!")
        print(f"   Response: {response}")
    except Exception as e:
        # Check if it's an auth error (which means connection works)
        error_str = str(e)
        if "JWT" in error_str or "auth" in error_str.lower() or "permission" in error_str.lower():
            print(f"✅ Connection works! (Auth error is expected)")
            print(f"   Error: {e}")
        else:
            print(f"⚠️  Query failed: {e}")
    
    # Test 5: Test auth endpoint
    print("\n🔐 Step 5: Testing Auth Login")
    print(f"   Using credentials: test@example.com / Test123!@#")
    print(f"   User ID: 9a89b048-30d9-4cdb-a90b-b243ae735bb0")
    
    try:
        auth_response = client.auth.sign_in_with_password({
            "email": "test@example.com",
            "password": "Test123!@#"
        })
        
        if auth_response.user:
            print(f"✅ AUTH WORKS! User logged in successfully!")
            print(f"   User ID: {auth_response.user.id}")
            print(f"   Email: {auth_response.user.email}")
            print(f"   Token: {auth_response.session.access_token[:50]}...")
            
            # Test 6: Fetch user profile
            print("\n👤 Step 6: Fetching User Profile")
            try:
                profile_response = client.table("user_profiles").select("*").eq("user_id", auth_response.user.id).single().execute()
                
                if profile_response.data:
                    print(f"✅ PROFILE FETCH WORKS!")
                    print(f"   Plan: {profile_response.data['plan_type']}")
                    print(f"   Credits: {profile_response.data['transcription_credits']}")
                else:
                    print(f"⚠️  No profile found. Did you run the INSERT query?")
            except Exception as e:
                print(f"❌ Profile fetch failed: {e}")
        else:
            print(f"❌ Login failed - no user returned")
            
    except Exception as e:
        print(f"❌ Auth login failed: {e}")
        error_str = str(e)
        if "credentials" in error_str.lower() or "password" in error_str.lower():
            print("\n📝 Action Required:")
            print("   The user test@example.com doesn't exist or password is wrong.")
            print("   Please create the user in Supabase Dashboard first.")
        elif "getaddrinfo" in error_str or "DNS" in error_str:
            print("\n🌐 Network Issue Detected:")
            print("   Your machine cannot reach Supabase servers.")
            print("   Check your internet connection or firewall settings.")
    
except ImportError:
    print("❌ supabase package not installed")
    print("   Run: pip install supabase")
except Exception as e:
    print(f"❌ Client initialization failed: {e}")

print("\n" + "=" * 50)
print("DIAGNOSTIC COMPLETE")
print("=" * 50)

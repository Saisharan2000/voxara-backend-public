"""
Simple diagnostic test for Supabase connectivity.
"""

import os
from dotenv import load_dotenv

load_dotenv()

print("=" * 50)
print("🔍 SUPABASE CONNECTION DIAGNOSTIC")
print("=" * 50)

# Check environment variables
print("\n1️⃣ Checking environment variables...")
url = os.getenv("SUPABASE_URL")
anon_key = os.getenv("SUPABASE_ANON_KEY")
service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")

print(f"   SUPABASE_URL: {url if url else '❌ MISSING'}")
print(f"   SUPABASE_ANON_KEY: {'✅ Found' if anon_key else '❌ MISSING'}")
print(f"   SUPABASE_SERVICE_ROLE_KEY: {'✅ Found' if service_key else '❌ MISSING'}")

if not all([url, anon_key, service_key]):
    print("\n❌ Missing credentials in .env file!")
    exit(1)

# Test basic HTTP connectivity
print("\n2️⃣ Testing HTTP connectivity...")
try:
    import requests
    response = requests.get(f"{url}/rest/v1/", timeout=10)
    print(f"   ✅ HTTP request successful (status: {response.status_code})")
except Exception as e:
    print(f"   ❌ HTTP request failed: {e}")
    print("\n💡 Troubleshooting:")
    print("   - Check your internet connection")
    print("   - Check if Supabase URL is correct")
    print("   - Try accessing the URL in a browser")
    exit(1)

# Test Supabase client initialization
print("\n3️⃣ Testing Supabase client...")
try:
    from supabase import create_client
    client = create_client(url, anon_key)
    print(f"   ✅ Supabase client created")
except Exception as e:
    print(f"   ❌ Client creation failed: {e}")
    exit(1)

# Test auth sign in
print("\n4️⃣ Testing authentication...")
try:
    response = client.auth.sign_in_with_password({
        "email": "test@example.com",
        "password": "Test123!@#"
    })
    
    if response.user:
        print(f"   ✅ Login successful!")
        print(f"   User ID: {response.user.id}")
        print(f"   Email: {response.user.email}")
        
        # Test profile fetch
        print("\n5️⃣ Testing profile fetch...")
        profile_response = client.table("user_profiles").select("*").eq("user_id", response.user.id).single().execute()
        
        if profile_response.data:
            print(f"   ✅ Profile found!")
            print(f"   Plan: {profile_response.data['plan_type']}")
            print(f"   Credits: {profile_response.data['transcription_credits']}")
        else:
            print(f"   ⚠️  Profile not found in database")
            print(f"   Run this SQL in Supabase:")
            print(f"   INSERT INTO user_profiles (user_id, plan_type, transcription_credits)")
            print(f"   VALUES ('{response.user.id}', 'free', 100);")
    else:
        print(f"   ❌ Login failed: No user returned")
        
except Exception as e:
    print(f"   ❌ Authentication failed: {e}")
    print(f"\n💡 This might mean:")
    print(f"   - User doesn't exist in Supabase Auth")
    print(f"   - Password is incorrect")
    print(f"   - Email provider is not enabled")

print("\n" + "=" * 50)
print("✅ DIAGNOSTIC COMPLETE")
print("=" * 50)

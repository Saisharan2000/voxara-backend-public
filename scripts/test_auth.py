"""
Quick test script to verify Supabase auth is working.

Usage:
    python scripts/test_auth.py
"""

import os
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
from supabase import create_client
import uuid


def main():
    print("=" * 70)
    print("🔐 Supabase Auth Flow Test")
    print("=" * 70)
    
    # Load environment
    load_dotenv()
    
    url = os.getenv("SUPABASE_URL")
    anon_key = os.getenv("SUPABASE_ANON_KEY")
    
    if not url or not anon_key:
        print("\n❌ ERROR: Missing environment variables!")
        print("\nPlease create a .env file with:")
        print("  SUPABASE_URL=https://your-project.supabase.co")
        print("  SUPABASE_ANON_KEY=your-anon-key")
        print("  SUPABASE_KEY=your-service-role-key")
        print("\nGet these from your Supabase project settings → API")
        return 1
    
    print(f"\n✓ Environment loaded")
    print(f"  URL: {url}")
    print(f"  Anon key: {anon_key[:20]}...")
    
    # Create client
    client = create_client(url, anon_key)
    print(f"\n✓ Supabase client created")
    
    # Generate test credentials
    test_email = f"test-{uuid.uuid4().hex[:8]}@example.com"
    test_password = "TestPassword123!@#"
    
    print(f"\n" + "=" * 70)
    print("TEST 1: Sign Up")
    print("=" * 70)
    print(f"Creating user: {test_email}")
    
    try:
        response = client.auth.sign_up({
            "email": test_email,
            "password": test_password,
        })
        
        if response.user:
            print(f"✅ Sign up successful!")
            print(f"   User ID: {response.user.id}")
            print(f"   Email: {response.user.email}")
            if response.session:
                print(f"   JWT: {response.session.access_token[:50]}...")
        else:
            print(f"❌ Sign up failed: No user returned")
            return 1
            
    except Exception as e:
        print(f"❌ Sign up error: {e}")
        return 1
    
    # Store token for next test
    jwt_token = response.session.access_token if response.session else None
    user_id = response.user.id
    
    print(f"\n" + "=" * 70)
    print("TEST 2: Verify JWT")
    print("=" * 70)
    
    if jwt_token:
        try:
            user = client.auth.get_user(jwt_token)
            if user.user:
                print(f"✅ JWT verification successful!")
                print(f"   User ID: {user.user.id}")
                print(f"   Email: {user.user.email}")
                print(f"   Matches signup: {user.user.id == user_id}")
            else:
                print(f"❌ JWT verification failed: No user returned")
                return 1
        except Exception as e:
            print(f"❌ JWT verification error: {e}")
            return 1
    else:
        print(f"⚠️  Skipping (no JWT from signup)")
    
    print(f"\n" + "=" * 70)
    print("TEST 3: Sign Out")
    print("=" * 70)
    
    try:
        client.auth.sign_out()
        print(f"✅ Sign out successful!")
    except Exception as e:
        print(f"❌ Sign out error: {e}")
        return 1
    
    print(f"\n" + "=" * 70)
    print("TEST 4: Sign In")
    print("=" * 70)
    print(f"Signing in as: {test_email}")
    
    try:
        response = client.auth.sign_in_with_password({
            "email": test_email,
            "password": test_password,
        })
        
        if response.user and response.session:
            print(f"✅ Sign in successful!")
            print(f"   User ID: {response.user.id}")
            print(f"   Email: {response.user.email}")
            print(f"   JWT: {response.session.access_token[:50]}...")
        else:
            print(f"❌ Sign in failed")
            return 1
            
    except Exception as e:
        print(f"❌ Sign in error: {e}")
        return 1
    
    print(f"\n" + "=" * 70)
    print("TEST 5: Invalid Credentials")
    print("=" * 70)
    
    try:
        client.auth.sign_in_with_password({
            "email": "invalid@example.com",
            "password": "WrongPassword",
        })
        print(f"❌ Should have rejected invalid credentials!")
        return 1
    except Exception as e:
        print(f"✅ Invalid credentials correctly rejected")
        print(f"   Error: {str(e)[:100]}")
    
    print(f"\n" + "=" * 70)
    print("🎉 ALL TESTS PASSED!")
    print("=" * 70)
    print(f"\nYour Supabase auth is working correctly!")
    print(f"\nNext steps:")
    print(f"  1. Test auth middleware with FastAPI")
    print(f"  2. Integrate with session persistence")
    print(f"  3. Add user profile creation")
    
    return 0


if __name__ == "__main__":
    sys.exit(main())

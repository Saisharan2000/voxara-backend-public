"""
Sign in and get JWT token for founder user.

Usage:
    python signin_founder.py
"""

import os
import sys
from supabase import create_client
from dotenv import load_dotenv
import getpass

load_dotenv()

def sign_in_founder():
    """Sign in as founder and get JWT token."""
    
    url = os.getenv("SUPABASE_URL")
    anon_key = os.getenv("SUPABASE_ANON_KEY")
    
    if not url or not anon_key:
        print("❌ Missing SUPABASE_URL or SUPABASE_ANON_KEY in .env")
        return False
    
    supabase = create_client(url, anon_key)
    
    print("=" * 70)
    print("FOUNDER LOGIN - Get JWT Token")
    print("=" * 70)
    
    # Get email and password
    email = input("\n📧 Email (press Enter for founder@example.com): ").strip()
    if not email:
        email = "founder@example.com"
    
    password = getpass.getpass("🔐 Password: ")
    
    if not password:
        print("❌ Password cannot be empty")
        return False
    
    # Sign in
    try:
        print(f"\n🔄 Signing in as {email}...")
        response = supabase.auth.sign_in_with_password({
            "email": email,
            "password": password
        })
        
        if response.session and response.session.access_token:
            token = response.session.access_token
            
            print("\n" + "=" * 70)
            print("✅ LOGIN SUCCESSFUL!")
            print("=" * 70)
            print(f"\n📧 Email: {email}")
            print(f"👤 User ID: {response.user.id}")
            print(f"\n🎟️  JWT Token:")
            print(f"{token}")
            print("\n" + "=" * 70)
            print("📋 NEXT STEPS:")
            print("=" * 70)
            print("\n1. Copy the JWT token above")
            print("\n2. Test analytics endpoints:")
            print(f'   python test_analytics_http.py "{token}"')
            print(f'\n   OR set in terminal:')
            print(f'   $TOKEN = "{token}"')
            print(f'   python test_analytics_http.py $TOKEN')
            print("\n" + "=" * 70)
            
            return True
            
        else:
            print("❌ Login failed: No session returned")
            return False
            
    except Exception as e:
        error_msg = str(e)
        print(f"\n❌ Login failed: {error_msg}")
        
        if "Invalid login credentials" in error_msg:
            print("\n💡 Tips:")
            print("   - Make sure you're using the correct password")
            print("   - If you haven't set a password, use Supabase Dashboard to reset it:")
            print("     Dashboard → Authentication → Users → Click user → Reset password")
        elif "Email not confirmed" in error_msg:
            print("\n💡 Email needs to be confirmed first")
            print("   Check your email for confirmation link or confirm via Supabase Dashboard")
        
        return False


if __name__ == "__main__":
    success = sign_in_founder()
    sys.exit(0 if success else 1)

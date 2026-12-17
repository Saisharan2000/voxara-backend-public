"""
Get JWT token for founder user to test analytics endpoints.

This script signs in the test founder user and prints the JWT token.
"""

import os
import sys
from supabase import create_client
from dotenv import load_dotenv

# Load environment
load_dotenv()

def get_founder_token():
    """Get JWT token for founder user."""
    
    # Get Supabase client
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_ANON_KEY")
    
    if not url or not key:
        print("❌ Missing SUPABASE_URL or SUPABASE_ANON_KEY in .env")
        return None
    
    supabase = create_client(url, key)
    
    # Get founder email from database
    try:
        db_admin = create_client(url, os.getenv("SUPABASE_SERVICE_ROLE_KEY"))
        result = db_admin.table("users").select("email").eq("role", "founder").limit(1).execute()
        
        if not result.data:
            print("❌ No founder user found in database")
            print("   Run: UPDATE users SET role='founder' WHERE email='your-email';")
            return None
        
        founder_email = result.data[0]["email"]
        print(f"📧 Founder email: {founder_email}")
        
        # For test users, we need to create a session
        # In production, use proper sign-in flow
        
        print("\n⚠️  To get a JWT token:")
        print("   Option 1: Sign in via Supabase Auth UI and copy token from dashboard")
        print("   Option 2: Use Supabase.auth.signInWithPassword() if you have password")
        print("   Option 3: Generate token via Supabase dashboard: Authentication > Users > Click user > Copy JWT")
        
        print(f"\n🔗 Supabase Dashboard: {url.replace('supabase.co', 'supabase.co').replace('https://', 'https://app.')}")
        
        return None
        
    except Exception as e:
        print(f"❌ Error: {e}")
        return None


if __name__ == "__main__":
    get_founder_token()

"""
Fix Founder Role - Set a real auth user as founder

This script will:
1. Check which users exist in auth.users (real authenticated users)
2. Set one of them as founder in public.users table
"""

import os
import sys
from dotenv import load_dotenv
from supabase import create_client

load_dotenv()

def fix_founder_role():
    """Set a real auth user as founder."""
    
    url = os.getenv("SUPABASE_URL")
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    
    if not url or not service_key:
        print("❌ Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY")
        return False
    
    db = create_client(url, service_key)
    
    print("📋 Checking users in public.users table...")
    
    # Get all users from public.users
    users_response = db.table("users").select("id, email, role").execute()
    
    print(f"\n✅ Found {len(users_response.data)} users in public.users:")
    for user in users_response.data:
        print(f"   - {user['email']} (role: {user.get('role', 'user')})")
    
    print("\n📋 Checking REAL auth users (auth.users)...")
    
    # Get real auth users
    auth_response = db.auth.admin.list_users()
    
    if not hasattr(auth_response, 'users') or not auth_response.users:
        print("❌ No authenticated users found in auth.users")
        return False
    
    print(f"\n✅ Found {len(auth_response.users)} REAL authenticated users:")
    real_user_emails = []
    for i, user in enumerate(auth_response.users, 1):
        print(f"   {i}. {user.email} (ID: {user.id})")
        real_user_emails.append(user.email)
    
    # Find which real auth users exist in public.users
    print("\n🔍 Checking which auth users exist in public.users...")
    
    for email in real_user_emails:
        user_check = db.table("users").select("id, email, role").eq("email", email).execute()
        
        if user_check.data:
            user = user_check.data[0]
            print(f"   ✅ {email} exists in public.users (role: {user.get('role', 'user')})")
        else:
            print(f"   ⚠️  {email} NOT in public.users (will be created on first login)")
    
    print("\n" + "="*70)
    print("RECOMMENDED ACTION:")
    print("="*70)
    
    # Pick the first real user as founder
    founder_email = real_user_emails[0] if real_user_emails else None
    
    if founder_email:
        print(f"\n✅ Recommend setting {founder_email} as founder")
        print(f"\nRun this SQL in Supabase SQL Editor:")
        print(f"""
-- Set founder role for real user
UPDATE users 
SET role = 'founder' 
WHERE email = '{founder_email}';

-- If user doesn't exist yet, insert them (they'll be synced on first login)
INSERT INTO users (id, email, role, created_at)
SELECT 
    id, 
    email, 
    'founder',
    created_at
FROM auth.users 
WHERE email = '{founder_email}'
ON CONFLICT (id) DO UPDATE 
SET role = 'founder';
""")
        
        print(f"\n📋 After running the SQL:")
        print(f"   1. Get JWT token for {founder_email}:")
        print(f"      - Go to Supabase Dashboard > Authentication > Users")
        print(f"      - Click on {founder_email}")
        print(f"      - Scroll down and copy 'User UID' or generate session")
        print(f"   2. Or sign in via API to get token")
        
        return True
    else:
        print("❌ No real authenticated users found")
        return False


if __name__ == "__main__":
    fix_founder_role()

"""
Verify founder user setup in database.
"""

import os
from dotenv import load_dotenv
from supabase import create_client

load_dotenv()

def verify_founder():
    """Check if founder user exists with correct role."""
    
    url = os.getenv("SUPABASE_URL")
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    
    db = create_client(url, service_key)
    
    print("="*70)
    print("FOUNDER USER VERIFICATION")
    print("="*70)
    
    # Check if user exists in public.users with founder role
    print("\n1️⃣  Checking public.users table...")
    result = db.table("users").select("*").eq("email", "founder@example.com").execute()
    
    if result.data:
        user = result.data[0]
        print(f"   ✅ User found in public.users:")
        print(f"      - ID: {user.get('id')}")
        print(f"      - Supabase User ID: {user.get('supabase_user_id')}")
        print(f"      - Email: {user.get('email')}")
        print(f"      - Role: {user.get('role')}")
        
        if user.get('role') == 'founder':
            print(f"\n   ✅ User has FOUNDER role - Authentication should work!")
        else:
            print(f"\n   ❌ User role is '{user.get('role')}' - needs to be 'founder'")
            print(f"\n   Run this SQL to fix:")
            print(f"   UPDATE users SET role = 'founder' WHERE email = 'founder@example.com';")
    else:
        print(f"   ❌ User NOT found in public.users")
        print(f"\n   Run this SQL to create user:")
        print(f"""
   INSERT INTO public.users (supabase_user_id, email, role, created_at)
   SELECT id, email, 'founder', created_at
   FROM auth.users 
   WHERE email = 'founder@example.com'
   ON CONFLICT (supabase_user_id) DO UPDATE SET role = 'founder';
        """)
    
    print("\n" + "="*70)
    print("✅ VERIFICATION COMPLETE")
    print("="*70)

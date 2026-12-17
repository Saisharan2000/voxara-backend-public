"""
Debug middleware authentication process.
"""

import os
from dotenv import load_dotenv
from supabase import create_client

load_dotenv()

def debug_auth(token):
    """Debug the authentication flow."""
    
    url = os.getenv("SUPABASE_URL")
    anon_key = os.getenv("SUPABASE_ANON_KEY")
    
    supabase = create_client(url, anon_key)
    
    print("="*70)
    print("AUTH DEBUGGING")
    print("="*70)
    
    # Step 1: Verify token
    print("\n1️⃣  Verifying JWT token...")
    try:
        response = supabase.auth.get_user(token)
        if response and response.user:
            user = response.user
            print(f"   ✅ Token valid!")
            print(f"      - User ID: {user.id}")
            print(f"      - Email: {user.email}")
        else:
            print("   ❌ Token invalid or expired")
            return
    except Exception as e:
        print(f"   ❌ Error: {e}")
        return
    
    # Step 2: Query public.users with supabase_user_id
    print(f"\n2️⃣  Querying public.users WHERE supabase_user_id = '{user.id}'...")
    try:
        user_record = supabase.table("users").select("*").eq("supabase_user_id", user.id).maybe_single().execute()
        
        print(f"   Response object: {type(user_record)}")
        print(f"   Has data attribute: {hasattr(user_record, 'data')}")
        
        if user_record and user_record.data:
            print(f"   ✅ User found in public.users:")
            print(f"      - ID: {user_record.data.get('id')}")
            print(f"      - Email: {user_record.data.get('email')}")
            print(f"      - Role: {user_record.data.get('role')}")
            print(f"      - Supabase User ID: {user_record.data.get('supabase_user_id')}")
        else:
            print(f"   ❌ User NOT found in public.users")
            print(f"   Response: {user_record}")
            
            # Try querying all users to see what's there
            print(f"\n3️⃣  Checking if user exists with different query...")
            all_users = supabase.table("users").select("*").eq("email", user.email).execute()
            if all_users.data:
                print(f"   ✅ Found by email: {all_users.data}")
            else:
                print(f"   ❌ Not found by email either")
                
    except Exception as e:
        print(f"   ❌ Query error: {e}")
        import traceback
        traceback.print_exc()
    
    print("\n" + "="*70)

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        debug_auth(sys.argv[1])
    else:
        print("Usage: python debug_auth.py YOUR_JWT_TOKEN")

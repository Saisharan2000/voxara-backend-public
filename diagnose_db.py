"""
Diagnostic script to check Supabase database state and RLS policies.
"""
import sys
sys.path.insert(0, r'C:\Users\<user>\Desktop\voice-notes-ai\backend_v2')

from core.database.connection import get_supabase_client
import os
from dotenv import load_dotenv

load_dotenv()

# Get service role client
client = get_supabase_client(use_service_role=True)

print("=" * 80)
print("SUPABASE DATABASE DIAGNOSTIC")
print("=" * 80)

# Check service role key being used
service_key = os.getenv('SUPABASE_SERVICE_ROLE_KEY')
print(f"\n1. SERVICE ROLE KEY: {service_key[:20]}...{service_key[-10:]}")

# Check if we can query pg_policies
print("\n2. CHECKING RLS POLICIES ON USERS TABLE:")
try:
    # Query policies directly via RPC or raw query
    result = client.rpc('pg_policies_check', {}).execute()
    print(f"   Policies: {result.data}")
except Exception as e:
    print(f"   Cannot query pg_policies via RPC: {e}")
    print("   Trying alternative method...")

# Check if users table exists and has data
print("\n3. CHECKING USERS TABLE:")
try:
    result = client.table("users").select("id").limit(5).execute()
    print(f"   ✓ Table exists, found {len(result.data)} users")
    for user in result.data:
        print(f"     - User ID: {user['id']}")
except Exception as e:
    print(f"   ✗ Error: {e}")

# Try to insert a test user
print("\n4. TESTING USER INSERT:")
from uuid import uuid4
test_supabase_id = uuid4()
test_email = f"diagnostic_{test_supabase_id}@test.com"

try:
    result = client.table("users").insert({
        "supabase_user_id": str(test_supabase_id),
        "email": test_email,
        "full_name": "Diagnostic Test",
        "is_active": True
    }).execute()
    print(f"   ✓ INSERT successful: {result.data}")
    
    # Clean up test user
    client.table("users").delete().eq("email", test_email).execute()
    print(f"   ✓ Cleanup successful")
except Exception as e:
    print(f"   ✗ INSERT failed: {e}")
    print(f"   Error details: {type(e).__name__}")

# Check all tables
print("\n5. CHECKING ALL TABLES:")
tables = ["users", "sessions", "transcripts", "subscriptions", "credits", 
          "credit_transactions", "invoices", "knowledge_chunks"]
for table in tables:
    try:
        result = client.table(table).select("*").limit(1).execute()
        print(f"   ✓ {table}: exists")
    except Exception as e:
        print(f"   ✗ {table}: {str(e)[:60]}")

# Execute raw SQL to check policies (using Supabase SQL)
print("\n6. CHECKING RLS STATUS VIA SQL:")
sql_query = """
SELECT 
    tablename, 
    rowsecurity as rls_enabled
FROM pg_tables 
WHERE schemaname = 'public' 
AND tablename IN ('users', 'sessions', 'transcripts')
ORDER BY tablename;
"""

print(f"   Attempting to run SQL check...")
print(f"   Note: Supabase Python client doesn't support raw SQL directly")
print(f"   You need to run this in Supabase SQL Editor:")
print(f"   {sql_query}")

print("\n" + "=" * 80)
print("DIAGNOSIS COMPLETE")
print("=" * 80)

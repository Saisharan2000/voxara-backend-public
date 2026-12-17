"""
Database Schema Verification Script

Purpose: Verify if database migrations have been deployed to Supabase.
Part of: Track 1 - System Activation (Infrastructure Verification)

This script checks:
1. Connection to Supabase
2. Existence of 8 core tables
3. pgvector extension status
4. RLS policies presence
5. Index creation status

Usage:
    cd backend_v2
    python verify_database_schema.py
"""

import os
import sys
from pathlib import Path

# Add backend_v2 to path
sys.path.insert(0, str(Path(__file__).parent))

from core.database.connection import get_supabase_client, reset_client
from dotenv import load_dotenv

# Load environment variables
load_dotenv()


def print_section(title: str):
    """Print section header."""
    print("\n" + "=" * 70)
    print(f"  {title}")
    print("=" * 70)


def verify_connection():
    """Verify Supabase connection works."""
    print_section("1. CONNECTION VERIFICATION")
    
    try:
        client = get_supabase_client(use_service_role=True)
        print("✅ Connected to Supabase successfully")
        print(f"   URL: {os.getenv('SUPABASE_URL')}")
        return True
    except Exception as e:
        print(f"❌ Connection failed: {e}")
        return False


def verify_tables():
    """Check if all 8 core tables exist."""
    print_section("2. TABLE EXISTENCE CHECK")
    
    expected_tables = [
        'users',
        'sessions', 
        'transcripts',
        'subscriptions',
        'credits',
        'credit_transactions',
        'invoices',
        'knowledge_chunks'
    ]
    
    client = get_supabase_client(use_service_role=True)
    results = {}
    
    for table in expected_tables:
        try:
            # Try to query table metadata (just count, no data needed)
            response = client.table(table).select('*', count='exact').limit(0).execute()
            exists = True
            count = response.count if hasattr(response, 'count') else 'unknown'
            print(f"✅ {table:<25} EXISTS (rows: {count})")
        except Exception as e:
            exists = False
            print(f"❌ {table:<25} MISSING")
            print(f"   Error: {str(e)[:80]}")
        
        results[table] = exists
    
    return results


def verify_pgvector():
    """Check if pgvector extension is enabled."""
    print_section("3. PGVECTOR EXTENSION CHECK")
    
    client = get_supabase_client(use_service_role=True)
    
    try:
        # Try to use the knowledge_chunks table which requires pgvector
        response = client.table('knowledge_chunks').select('id').limit(1).execute()
        print("✅ pgvector extension appears to be active")
        print("   (knowledge_chunks table accessible with VECTOR column)")
        return True
    except Exception as e:
        error_msg = str(e).lower()
        if 'does not exist' in error_msg or 'not found' in error_msg:
            print("❌ pgvector extension NOT active")
            print("   knowledge_chunks table not accessible")
        else:
            print(f"⚠️  Cannot verify pgvector: {str(e)[:80]}")
        return False


def verify_rls_policies():
    """Check if RLS policies are active by testing with different keys."""
    print_section("4. RLS POLICY VERIFICATION")
    
    print("\n4.1 Testing Service Role Access (should bypass RLS):")
    try:
        reset_client()
        client = get_supabase_client(use_service_role=True)
        response = client.table('users').select('id').limit(5).execute()
        count = len(response.data) if response.data else 0
        print(f"✅ Service role can access users table ({count} rows visible)")
    except Exception as e:
        print(f"❌ Service role access failed: {str(e)[:80]}")
    
    print("\n4.2 Testing Anon Key Access (should be blocked by RLS):")
    try:
        reset_client()
        client = get_supabase_client(use_service_role=False)
        response = client.table('users').select('id').limit(5).execute()
        count = len(response.data) if response.data else 0
        
        if count == 0:
            print(f"✅ Anon key blocked by RLS (0 rows visible - CORRECT)")
        else:
            print(f"⚠️  Anon key sees {count} rows - RLS may not be properly configured")
    except Exception as e:
        error_msg = str(e).lower()
        if 'permission denied' in error_msg or 'policy' in error_msg or '403' in error_msg:
            print(f"✅ Anon key properly blocked by RLS")
            print(f"   Error (expected): {str(e)[:80]}")
        else:
            print(f"⚠️  Unexpected error: {str(e)[:80]}")


def verify_indexes():
    """Check for critical indexes (approximate check)."""
    print_section("5. INDEX VERIFICATION (Approximate)")
    
    print("\nNote: Index verification requires direct SQL access.")
    print("Cannot verify indexes via Supabase client API.")
    print("Recommendation: Check Supabase Dashboard → Database → Indexes")
    print("\nExpected indexes:")
    print("  - idx_users_supabase_id")
    print("  - idx_sessions_user_id")
    print("  - idx_transcripts_user_id")
    print("  - idx_credits_user_id")
    print("  - idx_knowledge_chunks_user_id")
    print("  - idx_knowledge_chunks_embedding (for pgvector)")


def main():
    """Run all verification checks."""
    print("\n" + "=" * 70)
    print("  DATABASE SCHEMA VERIFICATION")
    print("  Track 1 - Task 1.1: Verify Database Deployment")
    print("=" * 70)
    print(f"\nSupabase URL: {os.getenv('SUPABASE_URL')}")
    print(f"Timestamp: {__import__('datetime').datetime.now().isoformat()}")
    
    # Run verification steps
    if not verify_connection():
        print("\n❌ VERIFICATION FAILED: Cannot connect to Supabase")
        print("   Check SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in .env")
        sys.exit(1)
    
    table_results = verify_tables()
    pgvector_active = verify_pgvector()
    verify_rls_policies()
    verify_indexes()
    
    # Summary
    print_section("VERIFICATION SUMMARY")
    
    total_tables = len(table_results)
    existing_tables = sum(1 for exists in table_results.values() if exists)
    
    print(f"\nTables: {existing_tables}/{total_tables} present")
    print(f"pgvector: {'✅ Active' if pgvector_active else '❌ Not Active'}")
    
    if existing_tables == total_tables and pgvector_active:
        print("\n✅ SCHEMA FULLY DEPLOYED")
        print("   All 8 tables exist")
        print("   pgvector extension active")
        print("   Ready for Track 1 Task 1.2 (RLS verification)")
        return 0
    elif existing_tables == 0:
        print("\n❌ SCHEMA NOT DEPLOYED")
        print("   No tables found")
        print("   Action Required: Apply migrations/001_initial_schema.sql")
        print("                    Apply migrations/002_pgvector_setup.sql")
        return 1
    else:
        print("\n⚠️  PARTIAL DEPLOYMENT DETECTED")
        print(f"   {existing_tables}/{total_tables} tables present")
        print("\n   Missing tables:")
        for table, exists in table_results.items():
            if not exists:
                print(f"     - {table}")
        print("\n   Action Required: Review and apply missing migrations")
        return 1


if __name__ == "__main__":
    try:
        exit_code = main()
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\n\n⚠️  Verification interrupted by user")
        sys.exit(130)
    except Exception as e:
        print(f"\n\n❌ UNEXPECTED ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

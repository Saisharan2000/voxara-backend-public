"""
Track 7 Pre-Flight Check

Verify database state before Track 7 implementation:
1. Check pgvector extension
2. Verify base schema exists (8 tables)
3. Check subscription_state column
4. List existing migrations

Usage:
    cd backend_v2
    python scripts/verify_track7_ready.py
"""

import os
import sys
from pathlib import Path

# Add backend_v2 to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv

# Load environment variables
load_dotenv()

def print_header(title: str):
    """Print section header."""
    print("\n" + "=" * 70)
    print(f"  {title}")
    print("=" * 70)

def check_supabase_connection():
    """Verify Supabase environment variables."""
    print_header("1. ENVIRONMENT VARIABLES")
    
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    
    if url:
        print(f"✅ SUPABASE_URL: {url[:30]}...")
    else:
        print("❌ SUPABASE_URL not found in .env")
        return False
    
    if key:
        print(f"✅ SUPABASE_SERVICE_ROLE_KEY: {key[:20]}...")
    else:
        print("❌ SUPABASE_SERVICE_ROLE_KEY not found in .env")
        return False
    
    return True

def check_existing_migrations():
    """List existing migration files."""
    print_header("2. EXISTING MIGRATIONS")
    
    migrations_dir = Path(__file__).parent.parent / "migrations"
    
    if not migrations_dir.exists():
        print("❌ Migrations directory not found")
        return []
    
    sql_files = sorted(migrations_dir.glob("*.sql"))
    migration_files = [f for f in sql_files if f.stem[0].isdigit()]
    
    if migration_files:
        print(f"Found {len(migration_files)} existing migrations:")
        for f in migration_files:
            print(f"   • {f.name}")
    else:
        print("No numbered migration files found")
    
    return migration_files

def check_database_connection():
    """Try to connect to database."""
    print_header("3. DATABASE CONNECTION TEST")
    
    try:
        from core.database.connection import get_supabase_client
        client = get_supabase_client(use_service_role=True)
        print("✅ Successfully connected to Supabase")
        return client
    except Exception as e:
        print(f"❌ Connection failed: {e}")
        return None

def check_pgvector_extension(client):
    """Check if pgvector is enabled."""
    print_header("4. PGVECTOR EXTENSION CHECK")
    
    if not client:
        print("⏭️ Skipped (no database connection)")
        return False
    
    try:
        # Try to query knowledge_chunks which has VECTOR column
        response = client.table('knowledge_chunks').select('id').limit(1).execute()
        print("✅ pgvector extension is enabled")
        print("   (knowledge_chunks table with VECTOR column accessible)")
        return True
    except Exception as e:
        error_msg = str(e).lower()
        if 'does not exist' in error_msg:
            print("⚠️  knowledge_chunks table doesn't exist yet")
            print("   (pgvector may be enabled but table not created)")
        elif 'type "vector" does not exist' in error_msg:
            print("❌ pgvector extension NOT enabled")
            print("   -> Need to enable in Supabase dashboard or run: CREATE EXTENSION vector;")
        else:
            print(f"⚠️  Could not verify pgvector: {str(e)[:80]}")
        return False

def check_base_tables(client):
    """Check if base tables exist."""
    print_header("5. BASE SCHEMA CHECK (8 tables expected)")
    
    if not client:
        print("⏭️ Skipped (no database connection)")
        return {}
    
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
    
    results = {}
    existing_count = 0
    
    for table in expected_tables:
        try:
            response = client.table(table).select('*', count='exact').limit(0).execute()
            count = response.count if hasattr(response, 'count') else '?'
            print(f"✅ {table:<25} EXISTS (rows: {count})")
            results[table] = True
            existing_count += 1
        except Exception as e:
            print(f"❌ {table:<25} MISSING")
            results[table] = False
    
    print(f"\nBase schema status: {existing_count}/8 tables exist")
    return results

def check_subscription_state_column(client):
    """Check if users.subscription_state column exists."""
    print_header("6. SUBSCRIPTION_STATE COLUMN CHECK")
    
    if not client:
        print("⏭️ Skipped (no database connection)")
        return False
    
    try:
        # Try to query subscription_state column
        response = client.table('users').select('id,subscription_state').limit(1).execute()
        print("✅ users.subscription_state column exists")
        return True
    except Exception as e:
        error_msg = str(e).lower()
        if 'column' in error_msg and 'does not exist' in error_msg:
            print("⚠️  users.subscription_state column NOT FOUND")
            print("   (May need to run Track 5 migration first)")
        else:
            print(f"⚠️  Could not verify subscription_state: {str(e)[:80]}")
        return False

def print_summary(checks):
    """Print summary of all checks."""
    print_header("TRACK 7 READINESS SUMMARY")
    
    all_passed = all(checks.values())
    
    for check, passed in checks.items():
        status = "✅" if passed else "❌"
        print(f"{status} {check}")
    
    print("\n" + "=" * 70)
    if all_passed:
        print("✅ READY FOR TRACK 7 IMPLEMENTATION")
        print("\nNext steps:")
        print("  1. Create migrations 007-017 in migrations/ directory")
        print("  2. Execute migrations via Supabase SQL Editor")
        print("  3. Run test data generation script")
        print("  4. Validate RLS policies")
    else:
        print("⚠️  BLOCKERS FOUND - Address issues before Track 7")
        print("\nRequired actions:")
        if not checks.get('Environment'):
            print("  • Add SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY to .env")
        if not checks.get('pgvector'):
            print("  • Enable pgvector extension in Supabase")
        if not checks.get('Base Schema'):
            print("  • Run base migrations (001_initial_schema.sql)")
    
    print("=" * 70)

def main():
    """Run all pre-flight checks."""
    print("\n" + "🔍 TRACK 7 PRE-FLIGHT CHECK ".center(70, "="))
    print("Verifying database ready for Track 7 implementation")
    
    checks = {}
    
    # Check 1: Environment
    checks['Environment'] = check_supabase_connection()
    
    # Check 2: Existing migrations
    migrations = check_existing_migrations()
    checks['Migrations'] = len(migrations) > 0
    
    # Check 3: Database connection
    client = check_database_connection()
    checks['Connection'] = client is not None
    
    # Check 4: pgvector extension
    checks['pgvector'] = check_pgvector_extension(client)
    
    # Check 5: Base tables
    base_tables = check_base_tables(client)
    checks['Base Schema'] = len([v for v in base_tables.values() if v]) >= 6  # At least 6/8 tables
    
    # Check 6: subscription_state column
    checks['subscription_state'] = check_subscription_state_column(client)
    
    # Print summary
    print_summary(checks)

if __name__ == '__main__':
    main()

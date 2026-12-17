"""
Apply Migration 025 - Analytics Top Users Functions

Creates optimized Postgres functions for top-users endpoint.
Run this before testing the analytics endpoints.

Usage:
    python apply_migration_025.py
"""

import os
from dotenv import load_dotenv
from supabase import create_client

# Load environment variables
load_dotenv()

def apply_migration():
    """Apply migration 025 to create top-users functions."""
    
    # Get service role client
    url = os.getenv("SUPABASE_URL")
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    
    if not url or not service_key:
        print("❌ Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY in .env")
        return False
    
    supabase = create_client(url, service_key)
    
    # Read migration file
    migration_file = "migrations/025_analytics_top_users_function.sql"
    
    try:
        with open(migration_file, 'r') as f:
            sql = f.read()
        
        print("="*70)
        print("APPLYING MIGRATION 025")
        print("="*70)
        print("\nCreating Postgres functions:")
        print("  - get_top_users_by_transcripts(p_limit)")
        print("  - get_top_users_by_knowledge_nodes(p_limit)\n")
        
        # Execute SQL via Supabase SQL Editor endpoint
        # Note: This requires the SQL to be executed directly in Supabase Dashboard
        # or via psql/direct connection
        
        print("⚠️  Migration SQL ready at:", migration_file)
        print("\nTo apply this migration:")
        print("  1. Copy the SQL from:", migration_file)
        print("  2. Go to Supabase Dashboard > SQL Editor")
        print("  3. Paste and run the SQL")
        print("\nAlternatively, if you have psql installed:")
        print("  psql $DATABASE_URL -f", migration_file)
        
        print("\n" + "="*70)
        print("✅ Migration 025 ready to apply")
        print("="*70)
        
        return True
        
    except FileNotFoundError:
        print(f"❌ Migration file not found: {migration_file}")
        return False
    except Exception as e:
        print(f"❌ Error preparing migration: {e}")
        return False


if __name__ == "__main__":
    apply_migration()

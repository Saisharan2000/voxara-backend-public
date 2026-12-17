"""
Manual Trash Purge Script

Manually triggers the trash cleanup function to delete entries older than 30 days.
Part of Track 8 Phase 8.3 - Legal Compliance & Data Integrity.

Usage:
    python scripts/purge_trash.py [--dry-run]
"""

import os
import sys
from pathlib import Path
from datetime import datetime
import argparse

# Add backend_v2 to Python path
backend_v2_dir = Path(__file__).parent.parent
sys.path.insert(0, str(backend_v2_dir))

from supabase import create_client
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Get Supabase credentials from environment
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")


def purge_old_trash(dry_run: bool = False):
    """
    Manually trigger trash purge operation.
    
    Args:
        dry_run: If True, only count entries without deleting
    
    Returns:
        Dict with purge results
    """
    print("=" * 70)
    print("TRASH PURGE OPERATION")
    print("=" * 70)
    print(f"Timestamp: {datetime.utcnow().isoformat()}")
    print(f"Mode: {'DRY RUN' if dry_run else 'LIVE EXECUTION'}")
    print()
    
    # Validate environment variables
    if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
        raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set in .env")
    
    # Initialize Supabase client
    supabase = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)
    
    if dry_run:
        # Count entries that would be deleted
        print("Counting trash entries older than 30 days...")
        
        result = supabase.rpc(
            'count_old_trash_entries',
            {'days_old': 30}
        ).execute()
        
        count = result.data if result.data else 0
        
        print(f"\n✓ Found {count} trash entries eligible for deletion")
        print("\nNo changes made (dry run mode)")
        
        return {
            'mode': 'dry_run',
            'count': count,
            'deleted': 0
        }
    
    else:
        # Execute purge
        print("Executing trash purge (deleting entries older than 30 days)...")
        
        result = supabase.rpc('purge_old_trash_entries').execute()
        
        if result.data and len(result.data) > 0:
            deleted_count = result.data[0]['deleted_count']
            execution_timestamp = result.data[0]['execution_timestamp']
            
            print(f"\n✓ Successfully purged {deleted_count} trash entries")
            print(f"  Execution completed at: {execution_timestamp}")
        else:
            print("\n✓ No trash entries found to purge")
            deleted_count = 0
        
        return {
            'mode': 'live',
            'deleted': deleted_count,
            'timestamp': datetime.utcnow().isoformat()
        }


def create_count_function_if_missing():
    """
    Create helper function for dry-run counting if it doesn't exist.
    This is a one-time setup for the dry-run feature.
    """
    supabase = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)
    
    count_function_sql = """
    CREATE OR REPLACE FUNCTION count_old_trash_entries(days_old INTEGER)
    RETURNS INTEGER AS $$
    DECLARE
        v_count INTEGER;
    BEGIN
        SELECT COUNT(*) INTO v_count
        FROM trash
        WHERE deleted_at < NOW() - INTERVAL '1 day' * days_old;
        
        RETURN v_count;
    END;
    $$ LANGUAGE plpgsql SECURITY DEFINER;
    """
    
    try:
        supabase.rpc('exec_sql', {'sql': count_function_sql}).execute()
        print("✓ Created count_old_trash_entries helper function")
    except Exception as e:
        # Function may already exist, ignore
        pass


def main():
    parser = argparse.ArgumentParser(
        description='Manually purge trash entries older than 30 days'
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Count entries without deleting (preview mode)'
    )
    
    args = parser.parse_args()
    
    try:
        # Ensure helper function exists for dry-run
        if args.dry_run:
            create_count_function_if_missing()
        
        # Execute purge
        result = purge_old_trash(dry_run=args.dry_run)
        
        print("\n" + "=" * 70)
        print("OPERATION SUMMARY")
        print("=" * 70)
        
        if result['mode'] == 'dry_run':
            print(f"Eligible entries: {result['count']}")
            print("Status: Preview complete (no changes made)")
        else:
            print(f"Deleted entries: {result['deleted']}")
            print("Status: Purge complete")
        
        print("=" * 70)
        
        sys.exit(0)
        
    except Exception as e:
        print(f"\n✗ Error during trash purge: {str(e)}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

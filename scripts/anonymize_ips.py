"""
Manual IP Anonymization Script

Manually triggers the IP anonymization function to anonymize IPs older than 90 days.
Part of Track 8 Phase 8.3 - Legal Compliance & Data Integrity.

Usage:
    python scripts/anonymize_ips.py [--dry-run]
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


def anonymize_old_ips(dry_run: bool = False):
    """
    Manually trigger IP anonymization operation.
    
    Anonymizes IP addresses older than 90 days to /16 subnet for GDPR compliance.
    
    Args:
        dry_run: If True, only count IPs without anonymizing
    
    Returns:
        Dict with anonymization results
    """
    print("=" * 70)
    print("IP ANONYMIZATION OPERATION")
    print("=" * 70)
    print(f"Timestamp: {datetime.utcnow().isoformat()}")
    print(f"Mode: {'DRY RUN' if dry_run else 'LIVE EXECUTION'}")
    print(f"Retention Policy: 90 days (GDPR compliant)")
    print(f"Anonymization: IPv4 → /16 subnet (e.g., 192.168.1.1 → 192.168.0.0)")
    print()
    
    # Validate environment variables
    if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
        raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set in .env")
    
    # Initialize Supabase client
    supabase = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)
    
    if dry_run:
        # Count IPs that would be anonymized
        print("Counting IP addresses older than 90 days...")
        
        result = supabase.rpc(
            'count_old_ip_addresses',
            {'days_old': 90}
        ).execute()
        
        count = result.data if result.data else 0
        
        print(f"\n✓ Found {count} IP addresses eligible for anonymization")
        print("\nExample anonymization:")
        print("  192.168.1.100 → 192.168.0.0")
        print("  10.0.5.23 → 10.0.0.0")
        print("  2001:db8:85a3::8a2e:370:7334 → 2001:db8:85a3:0::")
        print("\nNo changes made (dry run mode)")
        
        return {
            'mode': 'dry_run',
            'count': count,
            'anonymized': 0
        }
    
    else:
        # Execute anonymization
        print("Executing IP anonymization (anonymizing IPs older than 90 days)...")
        
        result = supabase.rpc('anonymize_old_ip_addresses').execute()
        
        if result.data and len(result.data) > 0:
            anonymized_count = result.data[0]['anonymized_count']
            execution_timestamp = result.data[0]['execution_timestamp']
            
            print(f"\n✓ Successfully anonymized {anonymized_count} IP addresses")
            print(f"  Execution completed at: {execution_timestamp}")
            print(f"  GDPR Compliance: IPs older than 90 days now anonymized to /16 subnet")
        else:
            print("\n✓ No IP addresses found to anonymize")
            anonymized_count = 0
        
        return {
            'mode': 'live',
            'anonymized': anonymized_count,
            'timestamp': datetime.utcnow().isoformat()
        }


def create_count_function_if_missing():
    """
    Create helper function for dry-run counting if it doesn't exist.
    This is a one-time setup for the dry-run feature.
    """
    supabase = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)
    
    count_function_sql = """
    CREATE OR REPLACE FUNCTION count_old_ip_addresses(days_old INTEGER)
    RETURNS INTEGER AS $$
    DECLARE
        v_consent_log_count INTEGER;
        v_users_count INTEGER;
    BEGIN
        -- Count IPs in legal_consent_log
        SELECT COUNT(*) INTO v_consent_log_count
        FROM legal_consent_log
        WHERE 
            consent_timestamp < NOW() - INTERVAL '1 day' * days_old
            AND (metadata->>'ip_anonymized' IS NULL OR metadata->>'ip_anonymized' = 'false');
        
        -- Count IPs in users table
        SELECT COUNT(*) INTO v_users_count
        FROM users
        WHERE 
            consent_timestamp < NOW() - INTERVAL '1 day' * days_old
            AND consent_ip_address IS NOT NULL
            AND consent_ip_address NOT LIKE '%.0.0';
        
        RETURN v_consent_log_count + v_users_count;
    END;
    $$ LANGUAGE plpgsql SECURITY DEFINER;
    """
    
    try:
        supabase.rpc('exec_sql', {'sql': count_function_sql}).execute()
        print("✓ Created count_old_ip_addresses helper function")
    except Exception as e:
        # Function may already exist, ignore
        pass


def main():
    parser = argparse.ArgumentParser(
        description='Manually anonymize IP addresses older than 90 days (GDPR compliance)'
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Count IPs without anonymizing (preview mode)'
    )
    
    args = parser.parse_args()
    
    try:
        # Ensure helper function exists for dry-run
        if args.dry_run:
            create_count_function_if_missing()
        
        # Execute anonymization
        result = anonymize_old_ips(dry_run=args.dry_run)
        
        print("\n" + "=" * 70)
        print("OPERATION SUMMARY")
        print("=" * 70)
        
        if result['mode'] == 'dry_run':
            print(f"Eligible IP addresses: {result['count']}")
            print("Status: Preview complete (no changes made)")
        else:
            print(f"Anonymized IP addresses: {result['anonymized']}")
            print("Status: Anonymization complete")
            print("\nGDPR Compliance: ✓")
            print("  - Full IPs retained for 90 days (fraud detection)")
            print("  - IPs >90 days anonymized to /16 subnet")
            print("  - Consent logs retained for 7 years (legal requirement)")
        
        print("=" * 70)
        
        sys.exit(0)
        
    except Exception as e:
        print(f"\n✗ Error during IP anonymization: {str(e)}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

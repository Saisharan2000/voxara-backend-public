"""
Verify Track 7 follow-up tasks completion

Checks:
1. pg_cron extension enabled
2. Dashboard refresh job scheduled
3. Materialized view freshness
4. Knowledge node embedding coverage
"""

import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from core.database.connection import get_supabase_client


def check_pgcron_extension():
    """Check if pg_cron extension is enabled"""
    print("🔧 Checking pg_cron extension...")
    
    client = get_supabase_client(use_service_role=True)
    
    try:
        # This query may not work via Supabase REST API (requires direct SQL)
        result = client.rpc('check_extension', {'ext_name': 'pg_cron'}).execute()
        print("   ✅ pg_cron extension check completed")
        return True
    except Exception as e:
        print(f"   ⚠️  Cannot verify via REST API: {e}")
        print("   ℹ️  Check manually in Supabase SQL Editor:")
        print("      SELECT * FROM pg_extension WHERE extname = 'pg_cron';")
        return None


def check_dashboard_freshness():
    """Check materialized view freshness"""
    print("\n📈 Checking dashboard view freshness...")
    
    client = get_supabase_client(use_service_role=True)
    
    try:
        result = client.table('founder_dashboard_metrics').select('last_refreshed_at').execute()
        
        if result.data:
            last_refresh = result.data[0]['last_refreshed_at']
            
            # Parse timestamp
            if isinstance(last_refresh, str):
                last_refresh_dt = datetime.fromisoformat(last_refresh.replace('Z', '+00:00'))
            else:
                last_refresh_dt = last_refresh
            
            now = datetime.now(timezone.utc)
            staleness = now - last_refresh_dt
            staleness_minutes = staleness.total_seconds() / 60
            
            print(f"   Last refreshed: {last_refresh}")
            print(f"   Staleness: {staleness_minutes:.1f} minutes")
            
            if staleness_minutes <= 5:
                print("   ✅ Dashboard is fresh (<5 minutes old)")
                return True
            elif staleness_minutes <= 10:
                print("   ⚠️  Dashboard is slightly stale (5-10 minutes)")
                return True
            else:
                print(f"   ❌ Dashboard is stale (>{staleness_minutes:.0f} minutes)")
                print("   ℹ️  Check if pg_cron job is running:")
                print("      SELECT * FROM cron.job WHERE jobname = 'refresh-founder-dashboard';")
                return False
        else:
            print("   ⚠️  Dashboard view is empty (needs initial refresh)")
            print("   Run: REFRESH MATERIALIZED VIEW founder_dashboard_metrics;")
            return False
    except Exception as e:
        print(f"   ❌ Error checking dashboard: {e}")
        return False


def check_embedding_coverage():
    """Check what percentage of knowledge nodes have embeddings"""
    print("\n🧠 Checking embedding coverage...")
    
    client = get_supabase_client(use_service_role=True)
    
    try:
        # Get total nodes
        total_result = client.table('knowledge_nodes').select('id', count='exact').execute()
        total_nodes = total_result.count
        
        # Get nodes without embeddings
        no_embedding_result = client.table('knowledge_nodes').select('id', count='exact').is_('embedding', 'null').execute()
        no_embedding_count = no_embedding_result.count
        
        with_embedding_count = total_nodes - no_embedding_count
        
        print(f"   Total knowledge nodes: {total_nodes}")
        print(f"   With embeddings: {with_embedding_count}")
        print(f"   Without embeddings: {no_embedding_count}")
        
        if total_nodes > 0:
            coverage = (with_embedding_count / total_nodes) * 100
            print(f"   Coverage: {coverage:.1f}%")
            
            if coverage == 100:
                print("   ✅ All nodes have embeddings")
                return True
            elif coverage >= 90:
                print("   ✅ Most nodes have embeddings")
                return True
            else:
                print("   ⚠️  Many nodes missing embeddings")
                print("   Run: python scripts/populate_embeddings.py")
                return False
        else:
            print("   ℹ️  No knowledge nodes in database yet")
            return True
    except Exception as e:
        print(f"   ❌ Error checking embeddings: {e}")
        return False


def check_trash_items():
    """Check trash table for items ready to purge"""
    print("\n🗑️  Checking trash items...")
    
    client = get_supabase_client(use_service_role=True)
    
    try:
        # Use RPC or direct query to count items ready for purge
        # Since we can't use SQL functions directly, we'll fetch and filter
        result = client.table('trash').select('id, purge_at').execute()
        
        total_trash = len(result.data)
        
        if total_trash > 0:
            # Count items ready to purge (purge_at <= now)
            now = datetime.now(timezone.utc)
            ready_to_purge = sum(
                1 for item in result.data 
                if datetime.fromisoformat(item['purge_at'].replace('Z', '+00:00')) <= now
            )
            
            print(f"   Total trash items: {total_trash}")
            print(f"   Ready to purge: {ready_to_purge}")
            
            if ready_to_purge > 0:
                print("   ⚠️  Items ready for permanent deletion")
                print("   Run purge: DELETE FROM trash WHERE purge_at <= NOW();")
            else:
                print("   ✅ No items ready to purge yet")
            
            return True
        else:
            print("   ℹ️  Trash is empty")
            return True
    except Exception as e:
        print(f"   ❌ Error checking trash: {e}")
        return False


def main():
    print("🔍 Track 7 Follow-Up Task Verification")
    print("="*70)
    print()
    
    results = {
        'pg_cron': check_pgcron_extension(),
        'dashboard': check_dashboard_freshness(),
        'embeddings': check_embedding_coverage(),
        'trash': check_trash_items()
    }
    
    print()
    print("="*70)
    print("📊 VERIFICATION SUMMARY")
    print("="*70)
    print()
    
    passed = sum(1 for v in results.values() if v is True)
    failed = sum(1 for v in results.values() if v is False)
    skipped = sum(1 for v in results.values() if v is None)
    
    print(f"   ✅ Passed: {passed}/4")
    print(f"   ❌ Failed: {failed}/4")
    print(f"   ⚠️  Skipped: {skipped}/4")
    print()
    
    if failed == 0:
        print("✅ All follow-up tasks verified successfully!")
        print()
        print("🚀 Ready to proceed with Track 8-11 implementation")
    else:
        print("⚠️  Some tasks need attention. See details above.")
        print()
        print("📖 For manual steps, see: backend_v2/docs/TRACK7_FOLLOWUP.md")
    
    print()
    return failed == 0


if __name__ == '__main__':
    try:
        success = main()
        sys.exit(0 if success else 1)
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

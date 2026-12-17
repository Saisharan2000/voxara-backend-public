"""
Check pg_cron job status and dashboard freshness
"""
import os
import sys
from pathlib import Path
from datetime import datetime, timezone

# Add backend_v2 to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.database.connection import get_supabase_client

def main():
    print("🔧 Checking pg_cron Job Status")
    print("=" * 70)
    
    try:
        supabase = get_supabase_client()
        
        # Get dashboard metrics
        dashboard = supabase.table("founder_dashboard_metrics").select("*").limit(1).execute()
        
        if dashboard.data:
            metrics = dashboard.data[0]
            last_refreshed = metrics.get('last_refreshed')
            
            print(f"📊 Dashboard Status:")
            print(f"   Last refreshed: {last_refreshed}")
            print(f"   Total users: {metrics.get('total_users')}")
            print(f"   Total transcripts: {metrics.get('total_transcripts')}")
            print(f"   Total knowledge nodes: {metrics.get('total_knowledge_nodes')}")
            
            if last_refreshed:
                # Parse the timestamp
                refreshed_time = datetime.fromisoformat(last_refreshed.replace('Z', '+00:00'))
                now = datetime.now(timezone.utc)
                age_seconds = (now - refreshed_time).total_seconds()
                age_minutes = age_seconds / 60
                
                print(f"\n⏱️  Age: {age_minutes:.1f} minutes")
                
                if age_minutes < 10:
                    print(f"   ✅ Fresh (less than 10 minutes old)")
                else:
                    print(f"   ⚠️  Stale (more than 10 minutes old)")
                    
        print(f"\n💡 pg_cron job should refresh every 5 minutes")
        print(f"   Wait 5-10 minutes and run this script again to verify auto-refresh")
        
        return 0
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return 1

if __name__ == "__main__":
    sys.exit(main())

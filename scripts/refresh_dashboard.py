"""
Manually refresh the founder_dashboard_metrics materialized view
"""
import os
import sys
from pathlib import Path

# Add backend_v2 to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.database.connection import get_supabase_client

def main():
    print("📈 Manually Refreshing Founder Dashboard...")
    print("=" * 70)
    
    try:
        supabase = get_supabase_client()
        
        # Call the refresh function
        result = supabase.rpc('refresh_founder_dashboard').execute()
        
        print("✅ Dashboard refreshed successfully!")
        print(f"   Response: {result.data}")
        
        # Verify it worked by checking the view
        dashboard = supabase.table("founder_dashboard_metrics").select("*").limit(1).execute()
        
        if dashboard.data:
            metrics = dashboard.data[0]
            print(f"\n📊 Current Dashboard Metrics:")
            print(f"   Last refreshed: {metrics.get('last_refreshed')}")
            print(f"   Total users: {metrics.get('total_users')}")
            print(f"   Total transcripts: {metrics.get('total_transcripts')}")
            print(f"   Total knowledge nodes: {metrics.get('total_knowledge_nodes')}")
        
        return 0
        
    except Exception as e:
        print(f"❌ Error: {e}")
        return 1

if __name__ == "__main__":
    sys.exit(main())

"""
Properly verify Track 7 completion with admin access
"""
import os
import sys
from pathlib import Path

# Add backend_v2 to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.database.connection import get_supabase_client

def main():
    print("🔍 Track 7 Deep Verification - Checking Everything")
    print("=" * 70)
    
    try:
        supabase = get_supabase_client()
        
        # Check what key we're using
        print("\n🔐 Authentication Check:")
        url = os.getenv("SUPABASE_URL", "not set")
        key_prefix = os.getenv("SUPABASE_KEY", "not set")[:20] + "..."
        print(f"   Supabase URL: {url}")
        print(f"   API Key: {key_prefix}")
        
        # Try direct SQL query for dashboard
        print("\n📊 Dashboard View Query (via RPC):")
        try:
            # First, let's check if the view exists and has data
            result = supabase.rpc('execute_sql', {
                'query': 'SELECT COUNT(*) as count FROM founder_dashboard_metrics'
            }).execute()
            print(f"   Result: {result.data}")
        except Exception as e:
            print(f"   RPC method failed: {e}")
            
        # Try direct table query
        print("\n📊 Dashboard View Query (via REST API):")
        try:
            dashboard = supabase.table("founder_dashboard_metrics").select("*").execute()
            print(f"   Rows returned: {len(dashboard.data)}")
            if dashboard.data:
                for row in dashboard.data:
                    print(f"   Data: {row}")
            else:
                print(f"   ⚠️  No data returned (possible RLS blocking)")
        except Exception as e:
            print(f"   Error: {e}")
        
        # Check embeddings directly
        print("\n🧠 Embeddings Verification:")
        nodes = supabase.table("knowledge_nodes").select("id, title, embedding").execute()
        print(f"   Total nodes: {len(nodes.data)}")
        
        with_embeddings = 0
        without_embeddings = 0
        
        for node in nodes.data:
            if node.get('embedding') and len(node.get('embedding', [])) > 0:
                with_embeddings += 1
                # Check first one for dimension
                if with_embeddings == 1:
                    dim = len(node['embedding'])
                    print(f"   First embedding dimension: {dim}")
                    if dim == 384:
                        print(f"      ✅ Correct (Sentence Transformers)")
                    else:
                        print(f"      ❌ Wrong (expected 384, got {dim})")
            else:
                without_embeddings += 1
                print(f"   ⚠️  Node without embedding: {node.get('title', node.get('id'))}")
        
        print(f"\n   Summary:")
        print(f"      With embeddings: {with_embeddings}")
        print(f"      Without embeddings: {without_embeddings}")
        print(f"      Coverage: {(with_embeddings/len(nodes.data)*100) if nodes.data else 0:.1f}%")
        
        if with_embeddings == len(nodes.data) and len(nodes.data) > 0:
            print(f"      ✅ Embeddings: COMPLETE")
        else:
            print(f"      ❌ Embeddings: INCOMPLETE")
        
        # Check pg_cron via manual SQL
        print("\n🔧 Manual Verification Needed:")
        print(f"   Run these queries in Supabase SQL Editor:")
        print(f"   ")
        print(f"   1. Check pg_cron extension:")
        print(f"      SELECT * FROM pg_extension WHERE extname = 'pg_cron';")
        print(f"   ")
        print(f"   2. Check cron job:")
        print(f"      SELECT * FROM cron.job WHERE jobname = 'refresh-founder-dashboard';")
        print(f"   ")
        print(f"   3. Check dashboard data directly:")
        print(f"      SELECT * FROM founder_dashboard_metrics;")
        print(f"   ")
        print(f"   4. Manually refresh dashboard:")
        print(f"      SELECT refresh_founder_dashboard();")
        
        return 0
        
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return 1

if __name__ == "__main__":
    sys.exit(main())

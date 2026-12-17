"""
Quick script to check the current embedding dimension in the database
"""
import os
import sys
from pathlib import Path

# Add backend_v2 to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.database.connection import get_supabase_client

def main():
    print("🔍 Checking embedding dimension in knowledge_nodes table...")
    print("=" * 70)
    
    try:
        supabase = get_supabase_client()
        
        # Query to check column details using Supabase RPC
        # We'll try to insert a test vector and see what dimension it expects
        result = supabase.table("knowledge_nodes").select("embedding").limit(1).execute()
        
        print(f"✅ Connection successful")
        print(f"   Query returned: {len(result.data)} rows")
        
        # Try to understand the error by attempting to update with different dimensions
        print("\n🧪 Testing dimension by attempting update...")
        
        # Get a node ID to test with
        nodes = supabase.table("knowledge_nodes").select("id").limit(1).execute()
        if nodes.data:
            test_id = nodes.data[0]["id"]
            print(f"   Using test node: {test_id}")
            
            # Try 384 dimensions
            try:
                test_vector_384 = [0.0] * 384
                supabase.table("knowledge_nodes").update({
                    "embedding": test_vector_384
                }).eq("id", test_id).execute()
                print("   ✅ 384 dimensions ACCEPTED - Migration 018 is applied!")
            except Exception as e:
                error_msg = str(e)
                if "1536" in error_msg:
                    print(f"   ❌ 384 dimensions REJECTED - Database expects 1536 dimensions")
                    print(f"   ⚠️  Migration 018 NOT applied or rollback was run")
                    print(f"\n   Error: {error_msg}")
                else:
                    print(f"   ❌ Error: {error_msg}")
        
    except Exception as e:
        print(f"❌ Error: {e}")
        return 1
    
    print("\n" + "=" * 70)
    print("💡 Action:")
    print("   If database expects 1536: Run migrations/018_embedding_dimension_fix.sql")
    print("   If database accepts 384: You're good to go!")
    
    return 0

if __name__ == "__main__":
    sys.exit(main())

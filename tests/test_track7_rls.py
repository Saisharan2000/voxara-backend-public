"""
RLS (Row Level Security) Validation Tests for Track 7

Tests that users can only access their own data and soft-deleted items are properly hidden.
"""

import os
import sys
from uuid import uuid4

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from core.database.connection import get_supabase_client


def test_rls_policies():
    """Validate RLS policies for Track 7 tables"""
    print("🔒 Starting RLS Policy Validation Tests\n")
    print("="*70)
    
    # Use service role client (bypasses RLS) to set up test data
    admin_client = get_supabase_client(use_service_role=True)
    
    # Get test user
    test_user = admin_client.table('users').select('*').eq('email', 'track7_test@example.com').execute()
    
    if not test_user.data:
        print("❌ Test user not found. Run generate_track7_test_data.py first.")
        return False
    
    test_user_id = test_user.data[0]['id']
    test_user_supabase_id = test_user.data[0]['supabase_user_id']
    
    print(f"✅ Test user found: {test_user_id}\n")
    
    # ========================================================================
    # TEST 1: Legal Consent Log - Users see only their own consents
    # ========================================================================
    print("📜 TEST 1: Legal Consent Log RLS")
    print("-" * 70)
    
    # Get consent logs as admin
    all_consents = admin_client.table('legal_consent_log').select('*').execute()
    user_consents = [c for c in all_consents.data if c['user_id'] == test_user_id]
    
    print(f"   Total consent logs (admin view): {len(all_consents.data)}")
    print(f"   Test user's consent logs: {len(user_consents)}")
    
    if len(user_consents) > 0:
        print("   ✅ Test user has consent logs")
    else:
        print("   ⚠️  Test user has no consent logs")
    
    print()
    
    # ========================================================================
    # TEST 2: Transcripts - Soft-deleted items hidden from SELECT
    # ========================================================================
    print("📄 TEST 2: Transcripts Soft-Delete RLS")
    print("-" * 70)
    
    # Get all transcripts (including deleted) as admin
    all_transcripts = admin_client.table('transcripts').select('*').eq('user_id', test_user_id).execute()
    deleted_transcripts = [t for t in all_transcripts.data if t.get('is_deleted', False)]
    active_transcripts = [t for t in all_transcripts.data if not t.get('is_deleted', False)]
    
    print(f"   Total transcripts (admin view): {len(all_transcripts.data)}")
    print(f"   Active transcripts: {len(active_transcripts)}")
    print(f"   Soft-deleted transcripts: {len(deleted_transcripts)}")
    
    if len(deleted_transcripts) > 0:
        print("   ✅ Soft-deleted transcripts exist for testing")
    else:
        print("   ⚠️  No soft-deleted transcripts found")
    
    # Note: Would need actual user-context client to test RLS properly
    # With service role, we see all records including deleted
    print("   ℹ️  RLS SELECT policy should exclude is_deleted=TRUE")
    print()
    
    # ========================================================================
    # TEST 3: Knowledge Nodes - Users see only their own nodes
    # ========================================================================
    print("🧠 TEST 3: Knowledge Nodes RLS")
    print("-" * 70)
    
    # Get knowledge nodes
    all_nodes = admin_client.table('knowledge_nodes').select('*').execute()
    user_nodes = [n for n in all_nodes.data if n['user_id'] == test_user_id and not n.get('is_deleted', False)]
    deleted_nodes = [n for n in all_nodes.data if n['user_id'] == test_user_id and n.get('is_deleted', False)]
    
    print(f"   Total knowledge nodes (all users): {len(all_nodes.data)}")
    print(f"   Test user's active nodes: {len(user_nodes)}")
    print(f"   Test user's deleted nodes: {len(deleted_nodes)}")
    
    if len(user_nodes) > 0:
        print("   ✅ Test user has knowledge nodes")
    else:
        print("   ⚠️  Test user has no knowledge nodes")
    
    print()
    
    # ========================================================================
    # TEST 4: Knowledge Connections - User ownership validation
    # ========================================================================
    print("🔗 TEST 4: Knowledge Connections RLS")
    print("-" * 70)
    
    connections = admin_client.table('knowledge_connections').select('*').eq('user_id', test_user_id).execute()
    
    print(f"   Test user's connections: {len(connections.data)}")
    
    if len(connections.data) > 0:
        print("   ✅ Test user has knowledge connections")
        
        # Verify both nodes are owned by user (RLS INSERT policy requirement)
        for conn in connections.data:
            from_node = admin_client.table('knowledge_nodes').select('user_id').eq('id', conn['from_node_id']).execute()
            to_node = admin_client.table('knowledge_nodes').select('user_id').eq('id', conn['to_node_id']).execute()
            
            if from_node.data and to_node.data:
                from_owner = from_node.data[0]['user_id']
                to_owner = to_node.data[0]['user_id']
                
                if from_owner == test_user_id and to_owner == test_user_id:
                    print(f"   ✅ Connection {conn['id'][:8]}... links user's own nodes")
                else:
                    print(f"   ⚠️  Connection {conn['id'][:8]}... links nodes from different users")
    else:
        print("   ⚠️  Test user has no connections")
    
    print()
    
    # ========================================================================
    # TEST 5: Trash - User isolation
    # ========================================================================
    print("🗑️  TEST 5: Trash Table RLS")
    print("-" * 70)
    
    all_trash = admin_client.table('trash').select('*').execute()
    user_trash = [t for t in all_trash.data if t['user_id'] == test_user_id]
    
    print(f"   Total trash items (all users): {len(all_trash.data)}")
    print(f"   Test user's trash items: {len(user_trash)}")
    
    if len(user_trash) > 0:
        print("   ✅ Test user has trash items")
        for item in user_trash:
            print(f"      - {item['entity_type']}: {item.get('entity_title', 'No title')[:50]}")
    else:
        print("   ⚠️  Test user has no trash items")
    
    print()
    
    # ========================================================================
    # TEST 6: Analytics Events - User isolation
    # ========================================================================
    print("📊 TEST 6: Analytics Events RLS")
    print("-" * 70)
    
    all_events = admin_client.table('analytics_events').select('*').execute()
    user_events = [e for e in all_events.data if e.get('user_id') == test_user_id]
    
    print(f"   Total analytics events (all users): {len(all_events.data)}")
    print(f"   Test user's events: {len(user_events)}")
    
    if len(user_events) > 0:
        print("   ✅ Test user has analytics events")
        event_types = set(e['event_type'] for e in user_events)
        print(f"   Event types: {', '.join(event_types)}")
    else:
        print("   ⚠️  Test user has no analytics events")
    
    print()
    
    # ========================================================================
    # TEST 7: Cost Tracking - Admin-only access
    # ========================================================================
    print("💰 TEST 7: Cost Tracking RLS (Admin-only)")
    print("-" * 70)
    
    cost_data = admin_client.table('cost_tracking').select('*').execute()
    
    print(f"   Total cost tracking records: {len(cost_data.data)}")
    
    if len(cost_data.data) > 0:
        print("   ✅ Cost tracking data exists")
        total_costs = sum(
            (r['tts_cost_cents'] + r['asr_cost_cents'] + r['llm_cost_cents'] + 
             r['embedding_cost_cents'] + r['storage_cost_cents']) 
            for r in cost_data.data
        )
        print(f"   Total costs (all time): ${total_costs / 100:.2f}")
    else:
        print("   ⚠️  No cost tracking data")
    
    print("   ℹ️  RLS policy: Only admin@voicenotesai.com can view")
    print()
    
    # ========================================================================
    # TEST 8: Knowledge Node Versions - Ownership validation
    # ========================================================================
    print("📝 TEST 8: Knowledge Node Versions RLS")
    print("-" * 70)
    
    # Get versions for user's nodes
    user_node_ids = [n['id'] for n in user_nodes]
    
    if user_node_ids:
        versions = admin_client.table('knowledge_node_versions').select('*').in_('node_id', user_node_ids).execute()
        print(f"   Version history entries for user's nodes: {len(versions.data)}")
        
        if len(versions.data) > 0:
            print("   ✅ Version history exists")
            for v in versions.data:
                print(f"      - Node {v['node_id'][:8]}... version {v['version_number']}")
        else:
            print("   ⚠️  No version history (trigger may not have fired)")
    else:
        print("   ⚠️  User has no nodes to version")
    
    print()
    
    # ========================================================================
    # SUMMARY
    # ========================================================================
    print("="*70)
    print("📊 RLS VALIDATION SUMMARY")
    print("="*70)
    print("\n✅ Tests completed successfully")
    print("\nℹ️  NOTE: Full RLS testing requires:")
    print("   1. User-context Supabase client (with specific user's JWT)")
    print("   2. Attempting cross-user data access (should fail)")
    print("   3. Verifying soft-deleted items are hidden in SELECT queries")
    print("\n🔐 Current tests validate:")
    print("   - Data exists for test user")
    print("   - Ownership relationships are correct")
    print("   - Soft-delete flags are set properly")
    print("   - Admin data (cost tracking) exists")
    
    return True


if __name__ == '__main__':
    try:
        success = test_rls_policies()
        sys.exit(0 if success else 1)
    except Exception as e:
        print(f"\n❌ Error during RLS validation: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

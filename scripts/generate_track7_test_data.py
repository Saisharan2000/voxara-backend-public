"""
Generate test data for Track 7 database schema validation

Purpose: Create comprehensive test data to validate:
- Legal consent tracking
- Knowledge system (nodes, connections, versions)
- Trash soft-delete
- Analytics events
- Cost tracking

Run after executing migrations 007-017.
"""

import os
import sys
from datetime import datetime, timedelta
from uuid import uuid4

# Add parent directory to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from core.database.connection import get_supabase_client


def generate_test_data():
    """Generate comprehensive test data for Track 7 validation"""
    client = get_supabase_client(use_service_role=True)
    print("🚀 Starting Track 7 test data generation...\n")
    
    # ========================================================================
    # STEP 1: Create test user with consent
    # ========================================================================
    print("📝 Step 1: Creating test user with legal consent...")
    
    # Check if test user already exists
    existing_user = client.table('users').select('*').eq('email', 'track7_test@example.com').execute()
    
    if existing_user.data:
        test_user = existing_user.data[0]
        print(f"   ✅ Using existing test user: {test_user['id']}")
    else:
        # Create new test user
        test_user_data = {
            'supabase_user_id': str(uuid4()),
            'email': 'track7_test@example.com',
            'full_name': 'Track 7 Test User',
            'legal_consent_version': 'v1.0.0',
            'consent_timestamp': datetime.utcnow().isoformat(),
            'consent_ip_address': '192.168.1.100',
            'consent_user_agent': 'Mozilla/5.0 (Track7TestBot)'
        }
        
        result = client.table('users').insert(test_user_data).execute()
        test_user = result.data[0]
        print(f"   ✅ Created test user: {test_user['id']}")
    
    user_id = test_user['id']
    
    # ========================================================================
    # STEP 2: Add legal consent log entry
    # ========================================================================
    print("\n📜 Step 2: Creating legal consent log entry...")
    
    consent_log_data = {
        'user_id': user_id,
        'tos_version': 'v1.0.0',
        'consent_method': 'signup',
        'ip_address': '192.168.1.100',
        'user_agent': 'Mozilla/5.0 (Track7TestBot)',
        'device_fingerprint': 'test_device_001',
        'metadata': {
            'browser': 'Chrome',
            'os': 'Windows',
            'test_run': True
        }
    }
    
    consent_result = client.table('legal_consent_log').insert(consent_log_data).execute()
    print(f"   ✅ Created consent log entry: {consent_result.data[0]['id']}")
    
    # ========================================================================
    # STEP 3: Create test sessions
    # ========================================================================
    print("\n🔗 Step 3: Creating test sessions...")
    
    sessions = []
    for i in range(3):
        session_data = {
            'user_id': user_id,
            'status': 'active',
            'metadata': {
                'test_session': True,
                'session_index': i
            }
        }
        
        result = client.table('sessions').insert(session_data).execute()
        sessions.append(result.data[0])
        print(f"   ✅ Created session {i+1}: {result.data[0]['id']}")
    
    # ========================================================================
    # STEP 4: Create transcripts with Track 7 enhancements
    # ========================================================================
    print("\n📄 Step 4: Creating test transcripts...")
    
    transcripts = []
    for i in range(3):
        transcript_data = {
            'user_id': user_id,
            'session_id': sessions[i]['id'],
            'content': f'Test transcript {i+1} content. This is a sample voice note about productivity.',
            'raw_text': f'Raw transcript {i+1} text from ASR',
            'edited_text': f'Edited transcript {i+1} - cleaned up version',
            'audio_url': f'https://storage.example.com/audio/track7_test_{i+1}.mp3',
            'audio_duration_seconds': 120 + (i * 30),
            'word_count': 50 + (i * 10),
            'is_deleted': False
        }
        
        result = client.table('transcripts').insert(transcript_data).execute()
        transcripts.append(result.data[0])
        print(f"   ✅ Created transcript {i+1}: {result.data[0]['id']}")
    
    # ========================================================================
    # STEP 5: Create knowledge nodes
    # ========================================================================
    print("\n🧠 Step 5: Creating knowledge nodes...")
    
    knowledge_nodes = []
    node_types = ['note', 'concept', 'question', 'insight', 'task']
    
    for i, node_type in enumerate(node_types):
        node_data = {
            'user_id': user_id,
            'title': f'Test {node_type} {i+1}',
            'content': f'This is a test {node_type} extracted from transcript. It contains important information about productivity and time management.',
            'node_type': node_type,
            'source_transcript_id': transcripts[i % len(transcripts)]['id'],
            'source_highlight_start': i * 10,
            'source_highlight_end': (i * 10) + 50,
            'is_deleted': False
        }
        
        # Note: embedding will be NULL initially (would be populated by backend service)
        result = client.table('knowledge_nodes').insert(node_data).execute()
        knowledge_nodes.append(result.data[0])
        print(f"   ✅ Created knowledge node ({node_type}): {result.data[0]['id']}")
    
    # ========================================================================
    # STEP 6: Create knowledge connections
    # ========================================================================
    print("\n🔗 Step 6: Creating knowledge connections...")
    
    connections = []
    connection_types = ['relates_to', 'expands_on', 'supports', 'questions']
    
    for i in range(min(4, len(knowledge_nodes) - 1)):
        connection_data = {
            'user_id': user_id,
            'from_node_id': knowledge_nodes[i]['id'],
            'to_node_id': knowledge_nodes[i + 1]['id'],
            'connection_type': connection_types[i],
            'strength': 0.75 + (i * 0.05),
            'reasoning': f'Test connection: {connection_types[i]} relationship',
            'created_by': 'system'
        }
        
        result = client.table('knowledge_connections').insert(connection_data).execute()
        connections.append(result.data[0])
        print(f"   ✅ Created connection ({connection_types[i]}): {result.data[0]['id']}")
    
    # ========================================================================
    # STEP 7: Update knowledge node to trigger version history
    # ========================================================================
    print("\n📝 Step 7: Testing knowledge node versioning...")
    
    first_node = knowledge_nodes[0]
    update_data = {
        'content': first_node['content'] + ' (Updated version with more details)',
        'title': first_node['title'] + ' (Edited)'
    }
    
    client.table('knowledge_nodes').update(update_data).eq('id', first_node['id']).execute()
    print(f"   ✅ Updated knowledge node to trigger version capture")
    
    # Check if version was created
    versions = client.table('knowledge_node_versions').select('*').eq('node_id', first_node['id']).execute()
    print(f"   ✅ Version history entries: {len(versions.data)}")
    
    # ========================================================================
    # STEP 8: Soft-delete items and add to trash
    # ========================================================================
    print("\n🗑️  Step 8: Testing soft-delete (trash)...")
    
    # Delete one transcript
    deleted_transcript = transcripts[2]
    
    # Update transcript to mark as deleted
    client.table('transcripts').update({'is_deleted': True, 'deleted_at': datetime.utcnow().isoformat()}).eq('id', deleted_transcript['id']).execute()
    
    # Add to trash table
    trash_data = {
        'user_id': user_id,
        'entity_type': 'transcript',
        'entity_id': deleted_transcript['id'],
        'entity_title': f"Transcript: {deleted_transcript['content'][:50]}...",
        'deletion_reason': 'Test deletion',
        'original_data': deleted_transcript,
        'purge_at': (datetime.utcnow() + timedelta(days=30)).isoformat()
    }
    
    trash_result = client.table('trash').insert(trash_data).execute()
    print(f"   ✅ Added transcript to trash: {trash_result.data[0]['id']}")
    
    # Delete one knowledge node
    deleted_node = knowledge_nodes[4]
    
    client.table('knowledge_nodes').update({'is_deleted': True, 'deleted_at': datetime.utcnow().isoformat()}).eq('id', deleted_node['id']).execute()
    
    trash_node_data = {
        'user_id': user_id,
        'entity_type': 'knowledge_node',
        'entity_id': deleted_node['id'],
        'entity_title': deleted_node['title'],
        'deletion_reason': 'Test deletion',
        'original_data': deleted_node,
        'purge_at': (datetime.utcnow() + timedelta(days=30)).isoformat()
    }
    
    trash_result2 = client.table('trash').insert(trash_node_data).execute()
    print(f"   ✅ Added knowledge node to trash: {trash_result2.data[0]['id']}")
    
    # ========================================================================
    # STEP 9: Create analytics events
    # ========================================================================
    print("\n📊 Step 9: Creating analytics events...")
    
    event_types = [
        'voice_recording_started',
        'voice_recording_completed',
        'transcript_created',
        'knowledge_node_created',
        'knowledge_query_submitted'
    ]
    
    for i, event_type in enumerate(event_types):
        event_data = {
            'user_id': user_id,
            'event_type': event_type,
            'event_category': 'engagement',
            'timestamp': (datetime.utcnow() - timedelta(hours=i)).isoformat(),
            'duration_ms': 1000 + (i * 500),
            'metadata': {
                'test_event': True,
                'event_index': i
            }
        }
        
        result = client.table('analytics_events').insert(event_data).execute()
        print(f"   ✅ Created analytics event ({event_type})")
    
    # ========================================================================
    # STEP 10: Add cost tracking data
    # ========================================================================
    print("\n💰 Step 10: Adding cost tracking data...")
    
    # Use helper function to add daily costs
    cost_query = """
    SELECT increment_daily_cost(
        %s::DATE,
        %s::INTEGER,
        %s::INTEGER,
        %s::INTEGER,
        %s::INTEGER,
        %s::INTEGER,
        %s::INTEGER,
        %s::REAL,
        %s::INTEGER,
        %s::INTEGER,
        %s::INTEGER,
        %s::REAL
    );
    """
    
    for i in range(3):
        date = (datetime.utcnow() - timedelta(days=i)).date()
        
        # Insert via table (function call requires psycopg2)
        cost_data = {
            'tracking_date': date.isoformat(),
            'tts_cost_cents': 150 + (i * 10),
            'asr_cost_cents': 200 + (i * 15),
            'llm_cost_cents': 500 + (i * 50),
            'embedding_cost_cents': 50 + (i * 5),
            'storage_cost_cents': 100 + (i * 10),
            'tts_characters': 10000 + (i * 1000),
            'asr_minutes': 15.5 + (i * 2.5),
            'llm_tokens_input': 50000 + (i * 5000),
            'llm_tokens_output': 25000 + (i * 2500),
            'embedding_tokens': 10000 + (i * 1000),
            'storage_gb': 2.5 + (i * 0.5)
        }
        
        # Upsert (if date exists, it will update)
        result = client.table('cost_tracking').upsert(cost_data).execute()
        print(f"   ✅ Added cost tracking for {date}")
    
    # ========================================================================
    # STEP 11: Verify founder dashboard view
    # ========================================================================
    print("\n📈 Step 11: Verifying founder dashboard view...")
    
    dashboard_data = client.table('founder_dashboard_metrics').select('*').execute()
    
    if dashboard_data.data:
        print(f"   ✅ Founder dashboard view populated")
        print(f"   📊 Last refreshed: {dashboard_data.data[0].get('last_refreshed_at')}")
    else:
        print(f"   ⚠️  Founder dashboard view is empty (may need manual refresh)")
    
    # ========================================================================
    # SUMMARY
    # ========================================================================
    print("\n" + "="*70)
    print("✅ TRACK 7 TEST DATA GENERATION COMPLETE")
    print("="*70)
    print(f"\n📊 Summary:")
    print(f"   - Test user: {user_id}")
    print(f"   - Sessions: {len(sessions)}")
    print(f"   - Transcripts: {len(transcripts)} created, 1 soft-deleted")
    print(f"   - Knowledge nodes: {len(knowledge_nodes)} created, 1 soft-deleted")
    print(f"   - Knowledge connections: {len(connections)}")
    print(f"   - Knowledge versions: {len(versions.data)}")
    print(f"   - Trash items: 2")
    print(f"   - Analytics events: {len(event_types)}")
    print(f"   - Cost tracking days: 3")
    print(f"\n🧪 Next steps:")
    print(f"   1. Run RLS validation tests")
    print(f"   2. Run performance benchmarks")
    print(f"   3. Update Track 7 completion report")
    

if __name__ == '__main__':
    try:
        generate_test_data()
    except Exception as e:
        print(f"\n❌ Error during test data generation: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

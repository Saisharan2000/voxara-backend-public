"""
Integration Tests for Delete API

Tests end-to-end soft-delete and restore workflows.
Part of Track 8 Phase 8.1 - Soft-Delete Enforcement.
"""

import pytest
from fastapi.testclient import TestClient
from uuid import uuid4, UUID
from datetime import datetime
from unittest.mock import patch

from api.app import create_app
from api.dependencies import get_current_user_id
from core.database.connection import get_supabase_client


_TEST_USER_UUID = UUID("aaaaaaaa-bbbb-cccc-dddd-000000000001")


# ============================================================================
# FIXTURES
# ============================================================================

@pytest.fixture
def client():
    """FastAPI test client with auth override."""
    app = create_app()
    app.dependency_overrides[get_current_user_id] = lambda: _TEST_USER_UUID
    with patch("api.entitlements.feature_gate.gate_feature"):
        yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def supabase_client():
    """Real Supabase client for setup/teardown."""
    return get_supabase_client(use_service_role=True)


@pytest.fixture
def test_user(supabase_client):
    """Create a test user for integration tests."""
    user_data = {
        'id': str(uuid4()),
        'supabase_user_id': str(uuid4()),
        'email': f'test-{uuid4()}@example.com',
        'full_name': 'Test User',
        'is_active': True
    }
    
    result = supabase_client.table('users').insert(user_data).execute()
    user = result.data[0]
    
    yield user
    
    # Cleanup
    try:
        supabase_client.table('users').delete().eq('id', user['id']).execute()
    except:
        pass


@pytest.fixture
def test_transcript(supabase_client, test_user):
    """Create a test transcript."""
    transcript_data = {
        'id': str(uuid4()),
        'user_id': test_user['id'],
        'raw_text': 'Test transcript for deletion',
        'edited_text': 'Test transcript for deletion',
        'is_deleted': False
    }
    
    result = supabase_client.table('transcripts').insert(transcript_data).execute()
    transcript = result.data[0]
    
    yield transcript
    
    # Cleanup
    try:
        supabase_client.table('transcripts').delete().eq('id', transcript['id']).execute()
    except:
        pass


@pytest.fixture
def test_knowledge_node(supabase_client, test_user):
    """Create a test knowledge node."""
    node_data = {
        'id': str(uuid4()),
        'user_id': test_user['id'],
        'title': 'Test Node',
        'content': 'Test content for deletion',
        'node_type': 'note',
        'is_deleted': False
    }
    
    result = supabase_client.table('knowledge_nodes').insert(node_data).execute()
    node = result.data[0]
    
    yield node
    
    # Cleanup
    try:
        supabase_client.table('knowledge_nodes').delete().eq('id', node['id']).execute()
    except:
        pass


# ============================================================================
# INTEGRATION TESTS
# ============================================================================

class TestSoftDeleteEndToEnd:
    """Test complete soft-delete workflows."""
    
    def test_delete_and_restore_transcript_workflow(self, client, supabase_client, test_transcript, test_user):
        """
        Test complete workflow: create → delete → verify in trash → restore → verify restored.
        """
        transcript_id = test_transcript['id']
        
        # Step 1: Delete transcript
        delete_response = client.request(
            "DELETE",
            f"/delete/transcripts/{transcript_id}",
            json={"reason": "Integration test"}
        )
        
        assert delete_response.status_code == 200
        delete_data = delete_response.json()
        assert delete_data['status'] == 'deleted'
        assert delete_data['entity_type'] == 'transcript'
        assert delete_data['recoverable'] is True
        
        # Step 2: Verify transcript is marked as deleted in database
        transcript_check = supabase_client.table('transcripts').select('is_deleted').eq('id', transcript_id).execute()
        assert transcript_check.data[0]['is_deleted'] is True
        
        # Step 3: Verify trash entry was created
        trash_entries = supabase_client.table('trash').select('*').eq('original_id', transcript_id).execute()
        assert len(trash_entries.data) > 0
        trash_id = trash_entries.data[0]['id']
        
        # Step 4: Get trash list via API
        trash_response = client.get("/delete/trash")
        assert trash_response.status_code == 200
        trash_data = trash_response.json()
        assert trash_data['count'] >= 1
        
        # Step 5: Restore from trash
        restore_response = client.post(f"/delete/trash/{trash_id}/restore")
        assert restore_response.status_code == 200
        restore_data = restore_response.json()
        assert restore_data['status'] == 'restored'
        
        # Step 6: Verify transcript is no longer deleted
        restored_check = supabase_client.table('transcripts').select('is_deleted').eq('id', transcript_id).execute()
        assert restored_check.data[0]['is_deleted'] is False
        
        # Step 7: Verify trash entry removed
        trash_check = supabase_client.table('trash').select('*').eq('id', trash_id).execute()
        assert len(trash_check.data) == 0
    
    def test_delete_knowledge_node_workflow(self, client, supabase_client, test_knowledge_node, test_user):
        """Test knowledge node deletion and restoration."""
        node_id = test_knowledge_node['id']
        
        # Delete knowledge node
        delete_response = client.request(
            "DELETE",
            f"/delete/knowledge-nodes/{node_id}",
            json={"reason": "Integration test"}
        )
        
        assert delete_response.status_code == 200
        assert delete_response.json()['status'] == 'deleted'
        
        # Verify is_deleted flag
        node_check = supabase_client.table('knowledge_nodes').select('is_deleted').eq('id', node_id).execute()
        assert node_check.data[0]['is_deleted'] is True
        
        # Verify trash entry
        trash_entries = supabase_client.table('trash').select('*').eq('original_id', node_id).execute()
        assert len(trash_entries.data) > 0
    
    def test_delete_nonexistent_entity_returns_404(self, client):
        """Test deleting non-existent entity returns 404."""
        fake_id = uuid4()
        
        response = client.request(
            "DELETE",
            f"/delete/transcripts/{fake_id}",
            json={"reason": "Test"}
        )
        
        assert response.status_code == 404
    
    def test_restore_nonexistent_trash_entry_returns_404(self, client):
        """Test restoring non-existent trash entry returns 404."""
        fake_trash_id = uuid4()
        
        response = client.post(f"/delete/trash/{fake_trash_id}/restore")
        
        assert response.status_code == 404
    
    def test_trash_list_filtering(self, client, supabase_client, test_transcript, test_knowledge_node):
        """Test trash list filtering by table."""
        # Delete both entities
        client.request("DELETE", f"/delete/transcripts/{test_transcript['id']}", json={})
        client.request("DELETE", f"/delete/knowledge-nodes/{test_knowledge_node['id']}", json={})
        
        # Get all trash
        all_trash = client.get("/delete/trash")
        assert all_trash.status_code == 200
        assert all_trash.json()['count'] >= 2
        
        # Filter by transcripts only
        transcript_trash = client.get("/delete/trash?table=transcripts")
        assert transcript_trash.status_code == 200
        filtered_data = transcript_trash.json()
        assert all(entry['original_table'] == 'transcripts' for entry in filtered_data['entries'])


# ============================================================================
# RUN TESTS
# ============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])

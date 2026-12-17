"""
Minimal test to debug search issue.
"""
import pytest
from uuid import UUID
from api.services.embedding_service import EmbeddingService

@pytest.mark.asyncio
async def test_minimal_search(client, test_user_id: UUID, supabase_client):
    """Minimal test to check if search finds inserted nodes."""
    embedding_service = EmbeddingService()
    
    # Insert node
    content = 'Python programming language'
    embedding = embedding_service.generate_embedding(content)
    
    result = supabase_client.table('knowledge_nodes').insert({
        'user_id': str(test_user_id),
        'content': content,
        'node_type': 'note',
        'embedding': embedding
    }).execute()
    
    node_id = result.data[0]['id']
    print(f"\n[DEBUG] Created node: {node_id}")
    print(f"[DEBUG] User ID: {test_user_id}")
    
    # Verify node exists
    check = supabase_client.table('knowledge_nodes').select('id, content, embedding').eq('id', node_id).execute()
    print(f"[DEBUG] Node exists: {len(check.data) > 0}")
    print(f"[DEBUG] Node has embedding: {check.data[0].get('embedding') is not None}")
    
    # Try search endpoint
    response = client.get('/search', params={'q': 'Python', 'mode': 'semantic'})
    print(f"[DEBUG] Search status: {response.status_code}")
    if response.status_code == 200:
        data = response.json()
        print(f"[DEBUG] Search results: {len(data.get('results', []))}")
        if data.get('results'):
            print(f"[DEBUG] First result: {data['results'][0].get('content', '')[:50]}")
    
    # Try chat endpoint  
    response = client.post('/chat', json={'question': 'What is Python?'})
    print(f"[DEBUG] Chat status: {response.status_code}")
    if response.status_code == 200:
        data = response.json()
        print(f"[DEBUG] Chat sources: {len(data.get('sources', []))}")
        print(f"[DEBUG] Chat answer: {data.get('answer', '')[:100]}")
    
    assert True  # Just for debugging

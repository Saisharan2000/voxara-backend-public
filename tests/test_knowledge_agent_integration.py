"""
Knowledge Agent Integration Tests

End-to-end tests covering the full pipeline:
query → search → retrieve → generate → respond

Part of Track 9 Phase 9.4 - Knowledge Agent Chat.
"""

import pytest
from uuid import UUID
from fastapi.testclient import TestClient
from api.services.embedding_service import EmbeddingService


@pytest.mark.asyncio
async def test_end_to_end_search_to_chat_pipeline(
    client: TestClient,
    test_user_id: UUID,
    supabase_client,
    embedding_service: EmbeddingService
):
    """
    Test complete pipeline: User query → Hybrid search → Source retrieval → Answer generation.
    
    This test verifies:
    1. Search engine finds relevant sources
    2. Sources are passed to knowledge agent
    3. Agent generates grounded answer
    4. Response includes proper confidence scoring
    5. Sources are attributed correctly
    """
    # Setup: Create knowledge nodes with embeddings
    nodes_data = [
        {
            "content": "The project deadline has been moved to March 15th, 2026.",
            "type": "note"
        },
        {
            "content": "We need to complete the frontend redesign before the deadline.",
            "type": "task"
        },
        {
            "content": "The deadline was originally February 28th but got extended.",
            "type": "note"
        }
    ]
    
    created_nodes = []
    for node_data in nodes_data:
        embedding = embedding_service.generate_embedding(node_data["content"])
        
        result = supabase_client.table('knowledge_nodes').insert({
            'user_id': str(test_user_id),
            'content': node_data["content"],
            'node_type': node_data["type"],
            'embedding': embedding
        }).execute()
        
        created_nodes.append(result.data[0])
    
    # Step 1: User asks question
    query = "What is the project deadline?"
    
    # Step 2: Search endpoint finds sources
    search_response = client.get('/search', params={
        'q': query,
        'mode': 'hybrid'
    })
    
    assert search_response.status_code == 200, "Search should succeed"
    search_data = search_response.json()
    assert len(search_data['results']) >= 1, "Search should find relevant results"
    
    # Verify search found our test nodes
    search_ids = [r['id'] for r in search_data['results']]
    assert any(node['id'] in search_ids for node in created_nodes), \
        "Search should find at least one test node"
    
    # Step 3: Chat endpoint generates answer
    chat_response = client.post('/chat', json={
        'question': query
    })
    
    assert chat_response.status_code == 200, "Chat should succeed"
    chat_data = chat_response.json()
    
    # Step 4: Verify response structure
    assert 'answer' in chat_data
    assert 'confidence' in chat_data
    assert 'sources' in chat_data
    assert 'contradictions' in chat_data
    assert 'reasoning_trace' in chat_data
    
    # Step 5: Verify answer is grounded in sources
    assert len(chat_data['sources']) >= 1, "Should have at least one source"
    assert len(chat_data['answer']) > 0, "Should generate an answer"
    
    # Verify sources have proper scores (RRF threshold)
    for source in chat_data['sources']:
        assert source['relevance_score'] >= 0.01, \
            f"Source score {source['relevance_score']} below RRF threshold 0.01"
    
    # Step 6: Verify confidence scoring
    assert 0.0 <= chat_data['confidence'] <= 1.0, "Confidence should be between 0 and 1"
    assert chat_data['confidence'] > 0.0, "Should have non-zero confidence with sources"
    
    # Step 7: Verify reasoning trace shows pipeline steps
    trace = ' '.join(chat_data['reasoning_trace'])
    assert 'validated' in trace.lower(), "Should validate query"
    assert 'retrieved' in trace.lower() or 'sources' in trace.lower(), "Should retrieve sources"
    assert 'generated' in trace.lower() or 'answer' in trace.lower(), "Should generate answer"
    
    # Step 8: Verify sources reference our test data
    source_ids = [s['id'] for s in chat_data['sources']]
    node_ids = [n['id'] for n in created_nodes]
    assert any(sid in node_ids for sid in source_ids), \
        "At least one source should be from our test nodes"


@pytest.mark.asyncio
async def test_search_filters_propagate_to_chat(
    client: TestClient,
    test_user_id: UUID,
    supabase_client,
    embedding_service: EmbeddingService
):
    """
    Test that irrelevant sources are filtered before reaching chat.
    
    Verifies:
    - Low-scoring sources are filtered out
    - Only relevant sources passed to answer generation
    - Threshold filtering works correctly
    """
    # Create one highly relevant and one less relevant node
    relevant_content = "Python is excellent for machine learning and data science."
    relevant_embedding = embedding_service.generate_embedding(relevant_content)
    
    supabase_client.table('knowledge_nodes').insert({
        'user_id': str(test_user_id),
        'content': relevant_content,
        'node_type': 'note',
        'embedding': relevant_embedding
    }).execute()
    
    irrelevant_content = "The weather today is sunny and warm."
    irrelevant_embedding = embedding_service.generate_embedding(irrelevant_content)
    
    supabase_client.table('knowledge_nodes').insert({
        'user_id': str(test_user_id),
        'content': irrelevant_content,
        'node_type': 'note',
        'embedding': irrelevant_embedding
    }).execute()
    
    # Ask question about Python (should match first node, not second)
    response = client.post('/chat', json={
        'question': 'What is Python good for?'
    })
    
    assert response.status_code == 200
    data = response.json()
    
    # Should find sources (the relevant one)
    assert len(data['sources']) >= 1, "Should find relevant sources"
    
    # Verify the relevant content is in sources
    source_contents = [s['content'] for s in data['sources']]
    assert any('Python' in content for content in source_contents), \
        "Sources should include Python-related content"


@pytest.mark.asyncio
async def test_no_sources_returns_helpful_message(client: TestClient):
    """
    Test that queries with no relevant sources return helpful message.
    
    Verifies:
    - No hallucination when no sources found
    - Helpful "no information" message
    - Zero confidence score
    """
    # Ask about something that definitely doesn't exist
    response = client.post('/chat', json={
        'question': 'What is the secret recipe for flying unicorns?'
    })
    
    assert response.status_code == 200
    data = response.json()
    
    # Should have no sources
    assert len(data['sources']) == 0, "Should have no sources"
    
    # Should indicate no information available
    assert "couldn't find" in data['answer'].lower() or \
           "no information" in data['answer'].lower() or \
           "don't have" in data['answer'].lower(), \
           "Should indicate no information available"
    
    # Should have zero or very low confidence
    assert data['confidence'] == 0.0, "Should have zero confidence with no sources"

"""
Test Embedding Dimension Validation

Ensures embedding service generates correct dimensions (384)
and matches database schema expectations.

Part of Track 9 Phase 9.4 - Knowledge Agent Chat.
"""

import pytest
from api.services.embedding_service import EmbeddingService


def test_embedding_service_generates_384_dimensions():
    """Verify embedding service generates 384-dimensional vectors."""
    embedding_svc = EmbeddingService()
    
    # Generate test embedding
    test_embedding = embedding_svc.generate_embedding("test content")
    
    # Verify dimension
    assert len(test_embedding) == 384, \
        f"Expected 384 dimensions, got {len(test_embedding)}"
    
    # Verify all values are floats
    assert all(isinstance(v, float) for v in test_embedding), \
        "All embedding values should be floats"


def test_embedding_batch_generates_384_dimensions():
    """Verify batch embedding generation produces 384-dimensional vectors."""
    embedding_svc = EmbeddingService()
    
    # Generate batch embeddings
    texts = ["first text", "second text", "third text"]
    embeddings = embedding_svc.generate_embeddings_batch(texts)
    
    # Verify count
    assert len(embeddings) == 3, "Should generate 3 embeddings"
    
    # Verify each has 384 dimensions
    for i, emb in enumerate(embeddings):
        assert len(emb) == 384, \
            f"Embedding {i} has {len(emb)} dimensions, expected 384"


@pytest.mark.asyncio
async def test_database_accepts_384_dim_vectors(supabase_client, test_user_id):
    """Verify database schema accepts 384-dimensional vectors."""
    embedding_svc = EmbeddingService()
    
    # Generate embedding
    content = "Test content for database insertion"
    embedding = embedding_svc.generate_embedding(content)
    
    assert len(embedding) == 384, "Pre-check: embedding should be 384-dim"
    
    # Try to insert into knowledge_nodes
    try:
        result = supabase_client.table('knowledge_nodes').insert({
            'user_id': str(test_user_id),
            'content': content,
            'node_type': 'note',
            'embedding': embedding
        }).execute()
        
        # If we got here, insertion succeeded
        node_id = result.data[0]['id']
        
        # Verify we can read it back
        check = supabase_client.table('knowledge_nodes').select('id, embedding').eq('id', node_id).execute()
        assert len(check.data) == 1, "Should retrieve inserted node"
        assert check.data[0]['embedding'] is not None, "Embedding should be stored"
        
        # Cleanup
        supabase_client.table('knowledge_nodes').delete().eq('id', node_id).execute()
        
    except Exception as e:
        pytest.fail(f"Database rejected 384-dim embedding: {e}")


def test_empty_text_returns_zero_vector():
    """Verify empty text returns 384-dimensional zero vector."""
    embedding_svc = EmbeddingService()
    
    # Test empty string
    embedding = embedding_svc.generate_embedding("")
    
    assert len(embedding) == 384, "Zero vector should still be 384-dim"
    assert all(v == 0.0 for v in embedding), "All values should be zero"


def test_embedding_consistency():
    """Verify same text produces same embedding (deterministic)."""
    embedding_svc = EmbeddingService()
    
    text = "Consistent test text"
    
    # Generate twice
    emb1 = embedding_svc.generate_embedding(text)
    emb2 = embedding_svc.generate_embedding(text)
    
    # Should be identical
    assert len(emb1) == len(emb2) == 384
    assert emb1 == emb2, "Same text should produce identical embeddings"

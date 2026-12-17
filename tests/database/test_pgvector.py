import pytest
pytestmark = pytest.mark.skip(reason="core.database.operations deleted in Phase 0.2 — tests reference dead code")

"""
Test pgvector functionality.

Validates:
- Storing embeddings (1536 dimensions)
- Semantic search (placeholder test)
- Vector dimension validation
- Knowledge chunk operations
"""

import pytest
from uuid import uuid4
from core.database.operations import (
    create_user,
    create_session,
    create_transcript,
    store_knowledge_chunk,
    semantic_search
)


@pytest.fixture
def test_user_with_transcript():
    """Create test user with session and transcript."""
    supabase_id = uuid4()
    email = f"vector_test_{supabase_id}@example.com"
    user = create_user(supabase_id, email, "Vector Test User")
    
    session = create_session(user["id"], {})
    transcript = create_transcript(user["id"], session["id"])
    
    return user, transcript


def test_store_knowledge_chunk(test_user_with_transcript):
    """Test storing knowledge chunk with embedding."""
    user, transcript = test_user_with_transcript
    
    # Create 1536-dimensional embedding (OpenAI ada-002 format)
    embedding = [0.1] * 1536
    
    chunk = store_knowledge_chunk(
        user["id"],
        transcript["id"],
        "This is a test knowledge chunk.",
        embedding,
        chunk_index=0,
        metadata={"source": "test"}
    )
    
    assert chunk is not None
    assert chunk["user_id"] == user["id"]
    assert chunk["transcript_id"] == transcript["id"]
    assert chunk["content"] == "This is a test knowledge chunk."
    assert chunk["chunk_index"] == 0
    assert chunk["word_count"] == 6


def test_embedding_dimension_validation(test_user_with_transcript):
    """Test embedding must be exactly 1536 dimensions."""
    user, transcript = test_user_with_transcript
    
    # Wrong dimension
    wrong_embedding = [0.1] * 768  # BERT dimension
    
    with pytest.raises(ValueError, match="1536 dimensions"):
        store_knowledge_chunk(
            user["id"],
            transcript["id"],
            "Test content",
            wrong_embedding,
            0,
            {}
        )


def test_store_multiple_chunks(test_user_with_transcript):
    """Test storing multiple knowledge chunks."""
    user, transcript = test_user_with_transcript
    
    embedding1 = [0.1] * 1536
    embedding2 = [0.2] * 1536
    embedding3 = [0.3] * 1536
    
    chunk1 = store_knowledge_chunk(user["id"], transcript["id"], "First chunk", embedding1, 0, {})
    chunk2 = store_knowledge_chunk(user["id"], transcript["id"], "Second chunk", embedding2, 1, {})
    chunk3 = store_knowledge_chunk(user["id"], transcript["id"], "Third chunk", embedding3, 2, {})
    
    assert chunk1["chunk_index"] == 0
    assert chunk2["chunk_index"] == 1
    assert chunk3["chunk_index"] == 2


def test_semantic_search_placeholder(test_user_with_transcript):
    """Test semantic search (placeholder implementation)."""
    user, transcript = test_user_with_transcript
    
    # Store some chunks
    embedding = [0.1] * 1536
    store_knowledge_chunk(user["id"], transcript["id"], "Machine learning basics", embedding, 0, {})
    store_knowledge_chunk(user["id"], transcript["id"], "Neural networks explained", embedding, 1, {})
    
    # Query embedding
    query_embedding = [0.15] * 1536
    
    # Search (placeholder - returns all user chunks)
    results = semantic_search(user["id"], query_embedding, limit=5)
    
    assert isinstance(results, list)
    # Since it's a placeholder, it returns all chunks for the user
    assert len(results) >= 2


def test_chunk_metadata_storage(test_user_with_transcript):
    """Test storing metadata with chunks."""
    user, transcript = test_user_with_transcript
    
    embedding = [0.1] * 1536
    metadata = {
        "source": "transcript",
        "timestamp": "2024-01-15T10:30:00Z",
        "speaker": "user"
    }
    
    chunk = store_knowledge_chunk(
        user["id"],
        transcript["id"],
        "Test content with metadata",
        embedding,
        0,
        metadata
    )
    
    assert chunk["metadata"] == metadata


def test_chunk_word_count_calculation(test_user_with_transcript):
    """Test word count is calculated correctly."""
    user, transcript = test_user_with_transcript
    
    embedding = [0.1] * 1536
    
    content = "This is a test sentence with exactly ten words here."
    chunk = store_knowledge_chunk(user["id"], transcript["id"], content, embedding, 0, {})
    
    # Word count should match actual words
    assert chunk["word_count"] == 10


def test_empty_chunk_content(test_user_with_transcript):
    """Test storing chunk with empty content."""
    user, transcript = test_user_with_transcript
    
    embedding = [0.1] * 1536
    
    chunk = store_knowledge_chunk(user["id"], transcript["id"], "", embedding, 0, {})
    
    assert chunk["content"] == ""
    assert chunk["word_count"] == 0


def test_chunk_ordering_by_index(test_user_with_transcript):
    """Test chunks can be retrieved in order."""
    from core.database.connection import get_supabase_client
    
    user, transcript = test_user_with_transcript
    
    embedding = [0.1] * 1536
    
    # Store chunks out of order
    store_knowledge_chunk(user["id"], transcript["id"], "Third", embedding, 2, {})
    store_knowledge_chunk(user["id"], transcript["id"], "First", embedding, 0, {})
    store_knowledge_chunk(user["id"], transcript["id"], "Second", embedding, 1, {})
    
    # Query in order
    db = get_supabase_client()
    result = db.table("knowledge_chunks").select("*").eq(
        "transcript_id", transcript["id"]
    ).order("chunk_index").execute()
    
    chunks = result.data
    assert len(chunks) >= 3
    assert chunks[0]["chunk_index"] == 0
    assert chunks[1]["chunk_index"] == 1
    assert chunks[2]["chunk_index"] == 2


def test_vector_search_dimension_validation(test_user_with_transcript):
    """Test semantic search validates query embedding dimensions."""
    user, transcript = test_user_with_transcript
    
    # Wrong dimension query
    wrong_query = [0.1] * 512
    
    with pytest.raises(ValueError, match="1536 dimensions"):
        semantic_search(user["id"], wrong_query, limit=5)


def test_chunk_belongs_to_transcript(test_user_with_transcript):
    """Test chunks are linked to correct transcript."""
    from core.database.connection import get_supabase_client
    
    user, transcript = test_user_with_transcript
    
    embedding = [0.1] * 1536
    chunk = store_knowledge_chunk(user["id"], transcript["id"], "Test", embedding, 0, {})
    
    # Verify linkage
    db = get_supabase_client()
    result = db.table("knowledge_chunks").select("*").eq("id", chunk["id"]).execute()
    
    retrieved_chunk = result.data[0]
    assert retrieved_chunk["transcript_id"] == transcript["id"]
    assert retrieved_chunk["user_id"] == user["id"]

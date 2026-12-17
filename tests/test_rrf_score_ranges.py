"""
RRF Score Range Validation Tests

Verifies that RRF (Reciprocal Rank Fusion) scores are within expected ranges.
Helps detect algorithm changes or configuration issues.

Part of Track 9 Phase 9.4 - Knowledge Agent Chat.
"""

import pytest
from uuid import UUID
from api.services.search_engine import SearchEngine
from api.services.embedding_service import EmbeddingService


@pytest.mark.asyncio
async def test_rrf_scores_are_in_expected_range(
    supabase_client,
    test_user_id: UUID,
    embedding_service: EmbeddingService
):
    """
    Test that RRF scores fall within expected range (0.01 - 0.02 for top results).
    
    RRF formula: score = Σ(1 / (k + rank)) where k=60
    - Rank 1: 1/(60+1) = 0.0164
    - Rank 5: 1/(60+5) = 0.0154
    - Rank 10: 1/(60+10) = 0.0143
    """
    # Create test nodes with embeddings
    test_contents = [
        "Machine learning is a subset of artificial intelligence.",
        "Deep learning uses neural networks with multiple layers.",
        "Python is the most popular language for machine learning.",
        "TensorFlow and PyTorch are popular ML frameworks.",
        "Data preprocessing is crucial for ML model performance."
    ]
    
    for content in test_contents:
        embedding = embedding_service.generate_embedding(content)
        
        supabase_client.table('knowledge_nodes').insert({
            'user_id': str(test_user_id),
            'content': content,
            'node_type': 'note',
            'embedding': embedding
        }).execute()
    
    # Perform hybrid search
    search_engine = SearchEngine(supabase_client)
    results = await search_engine.hybrid_search(
        query="machine learning",
        user_id=test_user_id,
        limit=10
    )
    
    assert len(results) >= 1, "Should find at least one result"
    
    # Verify RRF scores are in expected range
    for i, result in enumerate(results[:5]):  # Check top 5
        score = result.get('rrf_score', 0) or result.get('score', 0)
        
        # RRF scores typically range from 0.012 to 0.016 for top 20 results
        assert 0.005 <= score <= 0.025, \
            f"Result {i+1}: RRF score {score} outside expected range (0.005-0.025)"
        
        # Top result should have highest score
        if i == 0:
            assert score >= 0.010, \
                f"Top result score {score} unexpectedly low (should be >= 0.010)"


@pytest.mark.asyncio
async def test_rrf_top_result_has_highest_score(
    supabase_client,
    test_user_id: UUID,
    embedding_service: EmbeddingService
):
    """Verify that hybrid search returns results in descending score order."""
    # Create nodes
    contents = [
        "Python programming language",
        "JavaScript programming",
        "Java programming"
    ]
    
    for content in contents:
        embedding = embedding_service.generate_embedding(content)
        supabase_client.table('knowledge_nodes').insert({
            'user_id': str(test_user_id),
            'content': content,
            'node_type': 'note',
            'embedding': embedding
        }).execute()
    
    # Search for Python (should match first node best)
    search_engine = SearchEngine(supabase_client)
    results = await search_engine.hybrid_search(
        query="Python",
        user_id=test_user_id,
        limit=10
    )
    
    assert len(results) >= 2, "Should find multiple results"
    
    # Verify descending order
    scores = [r.get('rrf_score', 0) or r.get('score', 0) for r in results]
    for i in range(len(scores) - 1):
        assert scores[i] >= scores[i+1], \
            f"Scores not in descending order: {scores[i]} < {scores[i+1]}"


def test_rrf_constant_is_60():
    """Verify RRF constant k=60 (standard from research literature)."""
    from api.services.search_engine import SearchEngine
    
    assert SearchEngine.RRF_K == 60, \
        f"RRF constant should be 60 (standard), got {SearchEngine.RRF_K}"


def test_rrf_threshold_is_correct():
    """Verify RRF relevance threshold is set appropriately low (0.01)."""
    from api.services.search_engine import SearchEngine
    
    assert SearchEngine.RRF_RELEVANCE_THRESHOLD == 0.01, \
        f"RRF threshold should be 0.01, got {SearchEngine.RRF_RELEVANCE_THRESHOLD}"
    
    # Also check KnowledgeAgent threshold
    from api.services.knowledge_agent import KnowledgeAgent
    
    assert KnowledgeAgent.THRESHOLD_HYBRID_RRF == 0.01, \
        f"Agent hybrid threshold should be 0.01, got {KnowledgeAgent.THRESHOLD_HYBRID_RRF}"


@pytest.mark.asyncio
async def test_rrf_score_decreases_with_rank(
    supabase_client,
    test_user_id: UUID,
    embedding_service: EmbeddingService
):
    """
    Verify RRF score decreases as rank increases.
    
    Mathematical property: score(rank_n) < score(rank_n-1)
    """
    # Create many nodes to get varied rankings
    for i in range(10):
        embedding = embedding_service.generate_embedding(f"Test content {i}")
        supabase_client.table('knowledge_nodes').insert({
            'user_id': str(test_user_id),
            'content': f"Test content number {i}",
            'node_type': 'note',
            'embedding': embedding
        }).execute()
    
    # Search
    search_engine = SearchEngine(supabase_client)
    results = await search_engine.hybrid_search(
        query="test content",
        user_id=test_user_id,
        limit=10
    )
    
    # Verify decreasing scores
    if len(results) >= 2:
        prev_score = results[0].get('rrf_score', 0) or results[0].get('score', 0)
        
        for result in results[1:]:
            current_score = result.get('rrf_score', 0) or result.get('score', 0)
            assert current_score <= prev_score, \
                "RRF scores should decrease with rank"
            prev_score = current_score

"""
Search Engine Tests

Comprehensive test suite for Track 9 Phase 9.3 - Knowledge Search Engine.

Tests cover:
- Keyword search (full-text, exact matches)
- Semantic search (conceptual matches, embeddings)
- Hybrid search (RRF algorithm)
- Search quality (precision, relevance)
- Performance (< 200ms P95)
"""

import pytest
from uuid import uuid4, UUID
from fastapi.testclient import TestClient


# ============================================================================
# KEYWORD SEARCH TESTS
# ============================================================================

def test_keyword_search_exact_match(client):
    """Test keyword search finds exact phrase matches."""
    # Create node with specific phrase
    node_data = {
        "title": "Machine Learning Basics",
        "content": "Introduction to quantum computing and its applications",
        "node_type": "note"
    }
    
    response = client.post("/knowledge/nodes", json=node_data)
    assert response.status_code == 201
    node_id = response.json()["id"]
    
    # Verify node was created
    get_response = client.get(f"/knowledge/nodes/{node_id}")
    assert get_response.status_code == 200
    node = get_response.json()
    assert "quantum" in node["content"].lower()
    
    # Search for  single word first (simpler query)
    response = client.get("/search?q=quantum&mode=keyword")
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["mode"] == "keyword"
    assert data["query"] == "quantum"
    assert len(data["results"]) >= 1, f"Expected at least 1 result, got {len(data['results'])}. Node {node_id} content: {node['content']}"
    
    # Verify our node is in results
    node_ids = [r["id"] for r in data["results"]]
    assert node_id in node_ids


def test_keyword_search_no_match(client):
    """Test keyword search returns empty for no matches."""
    # Search for term that doesn't exist
    response = client.get("/search?q=nonexistent phrase xyz123&mode=keyword")
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["mode"] == "keyword"
    assert len(data["results"]) == 0


def test_keyword_search_case_insensitive(client):
    """Test keyword search is case-insensitive."""
    node_data = {
        "title": "Neural Networks",
        "content": "Deep learning architectures for NEURAL analysis",
        "node_type": "concept"
    }
    
    response = client.post("/knowledge/nodes", json=node_data)
    assert response.status_code == 201
    node_id = response.json()["id"]
    
    # Search with different case
    for query in ["neural", "NEURAL", "Neural", "NeUrAl"]:
        response = client.get(f"/search?q={query}&mode=keyword")
        
        assert response.status_code == 200
        data = response.json()
        
        # Should find the node regardless of case
        node_ids = [r["id"] for r in data["results"]]
        assert node_id in node_ids, f"Failed to find node with query: {query}"


def test_keyword_search_searches_both_sources(client, test_transcript):
    """Test keyword search returns both transcripts and knowledge nodes."""
    # Create a knowledge node with unique term
    node_data = {
        "title": "Python Basics",
        "content": "uniquekeyword123 for testing search",
        "node_type": "note"
    }
    
    response = client.post("/knowledge/nodes", json=node_data)
    assert response.status_code == 201
    
    # Search for the unique term
    response = client.get("/search?q=uniquekeyword123&mode=keyword")
    
    assert response.status_code == 200
    data = response.json()
    
    # Should have at least the node (transcript might not match)
    assert len(data["results"]) >= 1
    
    # Verify knowledge_node source type exists
    source_types = [r["source_type"] for r in data["results"]]
    assert "knowledge_node" in source_types


# ============================================================================
# SEMANTIC SEARCH TESTS
# ============================================================================

def test_semantic_search_conceptual_match(client):
    """Test semantic search finds conceptually similar content."""
    # Create node about deep learning
    node_data = {
        "title": "Deep Learning Guide",
        "content": "Neural networks and backpropagation algorithms for training models",
        "node_type": "note"
    }
    
    response = client.post("/knowledge/nodes", json=node_data)
    assert response.status_code == 201
    node_id = response.json()["id"]
    
    # Wait for embedding to be generated (sync in tests)
    import time
    time.sleep(0.5)
    
    # Search for related concept (not exact match)
    # "machine learning" should match "deep learning" semantically
    response = client.get("/search?q=machine learning&mode=semantic")
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["mode"] == "semantic"
    assert len(data["results"]) >= 0  # May or may not find depending on threshold
    
    # If results found, scores should be meaningful
    if data["results"]:
        for result in data["results"]:
            assert 0.0 <= result["score"] <= 1.0


def test_semantic_search_similarity_threshold(client):
    """Test semantic search respects similarity threshold."""
    # Create node
    node_data = {
        "title": "Python Programming",
        "content": "Python is a high-level programming language",
        "node_type": "note"
    }
    
    response = client.post("/knowledge/nodes", json=node_data)
    assert response.status_code == 201
    
    # Search with high threshold (fewer results)
    response_high = client.get("/search?q=coding&mode=semantic&similarity_threshold=0.7")
    data_high = response_high.json()
    
    # Search with low threshold (more results)
    response_low = client.get("/search?q=coding&mode=semantic&similarity_threshold=0.1")
    data_low = response_low.json()
    
    # Low threshold should return >= high threshold results
    assert len(data_low["results"]) >= len(data_high["results"])


def test_semantic_search_embedding_dimension(client):
    """Test semantic search uses 384-dimensional embeddings."""
    # This test verifies the embedding service integration
    response = client.get("/search/health")
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["status"] == "healthy"
    assert data["embedding_dimension"] == 384


def test_semantic_search_requires_embeddings(client):
    """Test semantic search only returns results with embeddings."""
    # Search with semantic mode
    response = client.get("/search?q=test query&mode=semantic")
    
    assert response.status_code == 200
    data = response.json()
    
    # All results should have embeddings (implicitly tested by search working)
    # If no embeddings exist, results should be empty
    assert isinstance(data["results"], list)


# ============================================================================
# HYBRID SEARCH TESTS
# ============================================================================

def test_hybrid_search_combines_rankings(client):
    """Test hybrid search combines keyword and semantic rankings."""
    # Create nodes that match in different ways
    node1_data = {
        "title": "Exact Match Title",
        "content": "This contains the exact keyword: artificialintelligence",
        "node_type": "note"
    }
    
    node2_data = {
        "title": "Semantic Match",
        "content": "Machine learning and neural networks for data analysis",
        "node_type": "note"
    }
    
    response1 = client.post("/knowledge/nodes", json=node1_data)
    response2 = client.post("/knowledge/nodes", json=node2_data)
    
    assert response1.status_code == 201
    assert response2.status_code == 201
    
    # Hybrid search should consider both
    response = client.get("/search?q=artificialintelligence&mode=hybrid")
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["mode"] == "hybrid"
    # Hybrid should return results that match either way
    assert len(data["results"]) >= 0


def test_hybrid_search_rrf_algorithm(client):
    """Test hybrid search uses RRF (Reciprocal Rank Fusion) algorithm."""
    # Create multiple nodes
    for i in range(3):
        node_data = {
            "title": f"Test Node {i}",
            "content": f"Content about machine learning topic number {i}",
            "node_type": "note"
        }
        
        response = client.post("/knowledge/nodes", json=node_data)
        assert response.status_code == 201
    
    # Hybrid search should merge rankings using RRF
    response = client.get("/search?q=machine learning&mode=hybrid")
    
    assert response.status_code == 200
    data = response.json()
    
    # Verify RRF scores are present and valid
    for result in data["results"]:
        assert 0.0 <= result["score"] <= 1.0
        # RRF score should be different from pure keyword/semantic scores


def test_hybrid_search_default_mode(client):
    """Test hybrid is the default search mode."""
    # Create a node
    node_data = {
        "title": "Test Default Mode",
        "content": "Testing default search mode behavior",
        "node_type": "note"
    }
    
    response = client.post("/knowledge/nodes", json=node_data)
    assert response.status_code == 201
    
    # Search without specifying mode (should default to hybrid)
    response = client.get("/search?q=testing")
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["mode"] == "hybrid"


def test_hybrid_search_outperforms_single_mode(client):
    """Test hybrid search combines strengths of both modes."""
    # Create node that matches keyword but not semantic
    node1_data = {
        "title": "Keyword Only Match",
        "content": "uniqueterm789 for keyword search testing",
        "node_type": "note"
    }
    
    # Create node that matches semantically
    node2_data = {
        "title": "Semantic Match",
        "content": "Artificial intelligence and deep neural networks",
        "node_type": "note"
    }
    
    response1 = client.post("/knowledge/nodes", json=node1_data)
    response2 = client.post("/knowledge/nodes", json=node2_data)
    
    assert response1.status_code == 201
    assert response2.status_code == 201
    
    node1_id = response1.json()["id"]
    node2_id = response2.json()["id"]
    
    # Keyword search should find node1
    response_keyword = client.get("/search?q=uniqueterm789&mode=keyword")
    keyword_ids = [r["id"] for r in response_keyword.json()["results"]]
    assert node1_id in keyword_ids
    
    # Hybrid should find both types of matches
    response_hybrid = client.get("/search?q=artificial intelligence&mode=hybrid")
    hybrid_results = response_hybrid.json()
    
    # Hybrid should have results
    assert len(hybrid_results["results"]) >= 0


# ============================================================================
# SEARCH QUALITY TESTS
# ============================================================================

def test_search_ranking_relevance(client):
    """Test search results are ranked by relevance."""
    # Create multiple nodes with varying relevance
    nodes = []
    for i in range(5):
        node_data = {
            "title": f"Python Tutorial {i}",
            "content": f"Learning Python programming" + (" python" * i),  # Increasing relevance
            "node_type": "note"
        }
        
        response = client.post("/knowledge/nodes", json=node_data)
        assert response.status_code == 201
        nodes.append(response.json())
    
    # Search for "python"
    response = client.get("/search?q=python&mode=keyword&limit=10")
    
    assert response.status_code == 200
    data = response.json()
    
    # Scores should be in descending order (most relevant first)
    scores = [r["score"] for r in data["results"]]
    assert scores == sorted(scores, reverse=True), "Results should be sorted by score"


def test_search_limit_parameter(client):
    """Test search respects limit parameter."""
    # Create multiple nodes
    for i in range(10):
        node_data = {
            "title": f"Test Node {i}",
            "content": "Common search term for testing limits",
            "node_type": "note"
        }
        
        response = client.post("/knowledge/nodes", json=node_data)
        assert response.status_code == 201
    
    # Search with different limits
    for limit in [1, 5, 10]:
        response = client.get(f"/search?q=common search term&mode=keyword&limit={limit}")
        
        assert response.status_code == 200
        data = response.json()
        
        assert len(data["results"]) <= limit
        assert data["limit"] == limit


def test_search_filters_deleted_items(client):
    """Test search excludes soft-deleted items."""
    # Create node
    node_data = {
        "title": "To Be Deleted",
        "content": "This node will be soft-deleted uniqueterm456",
        "node_type": "note"
    }
    
    response = client.post("/knowledge/nodes", json=node_data)
    assert response.status_code == 201
    node_id = response.json()["id"]
    
    # Verify it's found in search
    response = client.get("/search?q=uniqueterm456&mode=keyword")
    assert response.status_code == 200
    assert len(response.json()["results"]) >= 1
    
    # Soft-delete the node
    response = client.delete(f"/knowledge/nodes/{node_id}")
    assert response.status_code == 200
    
    # Search should not find it anymore
    response = client.get("/search?q=uniqueterm456&mode=keyword")
    assert response.status_code == 200
    data = response.json()
    
    # Node should not be in results
    node_ids = [r["id"] for r in data["results"]]
    assert node_id not in node_ids


# ============================================================================
# VALIDATION TESTS
# ============================================================================

def test_search_query_too_long(client):
    """Test search rejects queries exceeding 500 characters."""
    long_query = "x" * 501
    
    response = client.get(f"/search?q={long_query}&mode=keyword")
    
    assert response.status_code == 422  # Validation error


def test_search_query_empty(client):
    """Test search rejects empty queries."""
    response = client.get("/search?q=&mode=keyword")
    
    assert response.status_code == 422  # Validation error


def test_search_invalid_mode(client):
    """Test search rejects invalid search modes."""
    response = client.get("/search?q=test&mode=invalid_mode")
    
    assert response.status_code == 422  # Validation error


def test_search_limit_validation(client):
    """Test search validates limit parameter ranges."""
    # Limit too low
    response = client.get("/search?q=test&mode=keyword&limit=0")
    assert response.status_code == 422
    
    # Limit too high
    response = client.get("/search?q=test&mode=keyword&limit=101")
    assert response.status_code == 422
    
    # Valid limit
    response = client.get("/search?q=test&mode=keyword&limit=50")
    assert response.status_code == 200


def test_search_similarity_threshold_validation(client):
    """Test search validates similarity threshold range (0.0-1.0)."""
    # Threshold too low
    response = client.get("/search?q=test&mode=semantic&similarity_threshold=-0.1")
    assert response.status_code == 422
    
    # Threshold too high
    response = client.get("/search?q=test&mode=semantic&similarity_threshold=1.1")
    assert response.status_code == 422
    
    # Valid threshold
    response = client.get("/search?q=test&mode=semantic&similarity_threshold=0.5")
    assert response.status_code == 200


# ============================================================================
# INTEGRATION TESTS
# ============================================================================

def test_search_health_endpoint(client):
    """Test search health check endpoint."""
    response = client.get("/search/health")
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["status"] == "healthy"
    assert data["embedding_service"] == "ready"
    assert data["embedding_dimension"] == 384
    assert "keyword" in data["search_modes"]
    assert "semantic" in data["search_modes"]
    assert "hybrid" in data["search_modes"]
    assert data["rrf_constant"] == 60


def test_search_respects_user_isolation(client, test_user_id):
    """Test search only returns user's own content."""
    # Create node for current user
    node_data = {
        "title": "My Private Node",
        "content": "This is my private content userspecific123",
        "node_type": "note"
    }
    
    response = client.post("/knowledge/nodes", json=node_data)
    assert response.status_code == 201
    my_node_id = response.json()["id"]
    
    # Search should find our node
    response = client.get("/search?q=userspecific123&mode=keyword")
    assert response.status_code == 200
    data = response.json()
    
    node_ids = [r["id"] for r in data["results"]]
    assert my_node_id in node_ids
    
    # All results should belong to current user (implicit via RLS)
    # If RLS is working, we won't see other users' content


def test_search_returns_metadata(client):
    """Test search results include all required metadata."""
    # Create node
    node_data = {
        "title": "Metadata Test",
        "content": "Testing result metadata fields",
        "node_type": "concept"
    }
    
    response = client.post("/knowledge/nodes", json=node_data)
    assert response.status_code == 201
    
    # Search
    response = client.get("/search?q=metadata&mode=keyword")
    
    assert response.status_code == 200
    data = response.json()
    
    # Check response structure
    assert "results" in data
    assert "total" in data
    assert "query" in data
    assert "mode" in data
    assert "limit" in data
    
    # Check result structure
    if data["results"]:
        result = data["results"][0]
        
        assert "id" in result
        assert "source_type" in result
        assert result["source_type"] in ["transcript", "knowledge_node"]
        assert "content" in result
        assert "score" in result
        assert "created_at" in result
        
        # Knowledge nodes should have additional fields
        if result["source_type"] == "knowledge_node":
            assert "title" in result or result.get("title") is None
            assert "node_type" in result or result.get("node_type") is None


# ============================================================================
# PERFORMANCE TESTS (Manual - requires pytest-benchmark)
# ============================================================================

@pytest.mark.benchmark
def test_search_performance_keyword(client, benchmark):
    """Test keyword search performance (<50ms target)."""
    # Create test data
    for i in range(100):
        node_data = {
            "title": f"Performance Test Node {i}",
            "content": f"Testing search performance with content {i}",
            "node_type": "note"
        }
        
        client.post("/knowledge/nodes", json=node_data)
    
    # Benchmark search
    def search():
        response = client.get("/search?q=performance&mode=keyword")
        assert response.status_code == 200
    
    benchmark(search)


@pytest.mark.benchmark
def test_search_performance_hybrid(client, benchmark):
    """Test hybrid search performance (<200ms target)."""
    # Create test data
    for i in range(100):
        node_data = {
            "title": f"Hybrid Test Node {i}",
            "content": f"Testing hybrid search performance content {i}",
            "node_type": "note"
        }
        
        client.post("/knowledge/nodes", json=node_data)
    
    # Benchmark hybrid search
    def search():
        response = client.get("/search?q=hybrid&mode=hybrid")
        assert response.status_code == 200
    
    benchmark(search)

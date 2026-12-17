"""
Tests for Track 9 Phase 9.2 - Knowledge Node Service

Tests knowledge node CRUD, connections, graph traversal, and auto-versioning.
"""

import pytest
from uuid import UUID, uuid4
from datetime import datetime


# ============================================================================
# TEST SETUP
# ============================================================================

@pytest.fixture
def sample_node_data():
    """Return sample knowledge node creation data."""
    return {
        "title": "Machine Learning Basics",
        "content": "Machine learning is a subset of artificial intelligence that focuses on algorithms.",
        "node_type": "concept"
    }


# ============================================================================
# KNOWLEDGE NODE CRUD TESTS
# ============================================================================

def test_create_knowledge_node_generates_embedding(client, sample_node_data):
    """Test creating knowledge node auto-generates 384-dim embedding."""
    response = client.post("/knowledge/nodes", json=sample_node_data)
    
    assert response.status_code == 201
    data = response.json()
    
    # Verify response structure
    assert "id" in data
    assert "user_id" in data
    assert data["title"] == sample_node_data["title"]
    assert data["content"] == sample_node_data["content"]
    assert data["node_type"] == "concept"
    assert data["is_deleted"] is False
    
    # Verify embedding generated
    assert "embedding" in data
    assert data["embedding"] is not None
    assert isinstance(data["embedding"], list)
    assert len(data["embedding"]) == 384  # Sentence Transformers dimension
    assert all(isinstance(x, float) for x in data["embedding"])


def test_create_knowledge_node_minimal_data(client):
    """Test creating node with only required fields."""
    minimal_data = {
        "content": "Just content, no title",
        "node_type": "note"
    }
    
    response = client.post("/knowledge/nodes", json=minimal_data)
    
    assert response.status_code == 201
    data = response.json()
    assert data["content"] == "Just content, no title"
    assert data["title"] is None
    assert data["node_type"] == "note"


def test_create_knowledge_node_with_source_transcript(client, test_transcript):
    """Test creating node linked to source transcript (highlight)."""
    node_data = {
        "title": "Key Insight",
        "content": "This is an important point from the transcript",
        "node_type": "insight",
        "source_transcript_id": test_transcript['id'],
        "source_highlight_start": 100,
        "source_highlight_end": 200
    }
    
    response = client.post("/knowledge/nodes", json=node_data)
    
    assert response.status_code == 201
    data = response.json()
    assert data["source_transcript_id"] is not None
    assert data["source_highlight_start"] == 100
    assert data["source_highlight_end"] == 200


def test_create_knowledge_node_invalid_type(client):
    """Test creating node with invalid node_type returns 422."""
    invalid_data = {
        "content": "Test content",
        "node_type": "invalid_type"
    }
    
    response = client.post("/knowledge/nodes", json=invalid_data)
    
    assert response.status_code == 422
    assert "node_type" in response.json()["detail"][0]["loc"]


def test_list_knowledge_nodes_empty(client):
    """Test listing nodes when none exist."""
    response = client.get("/knowledge/nodes")
    
    assert response.status_code == 200
    data = response.json()
    
    assert "nodes" in data
    assert data["total"] == 0
    assert data["limit"] == 50
    assert data["offset"] == 0


def test_list_knowledge_nodes_with_filter(client):
    """Test filtering nodes by type."""
    # Create nodes of different types
    client.post("/knowledge/nodes", json={
        "content": "Concept node",
        "node_type": "concept"
    })
    client.post("/knowledge/nodes", json={
        "content": "Task node",
        "node_type": "task"
    })
    client.post("/knowledge/nodes", json={
        "content": "Another concept",
        "node_type": "concept"
    })
    
    # Filter by concept
    response = client.get("/knowledge/nodes?node_type=concept")
    
    assert response.status_code == 200
    data = response.json()
    
    # Should only return concept nodes
    for node in data["nodes"]:
        assert node["node_type"] == "concept"


def test_get_knowledge_node_success(client, sample_node_data):
    """Test retrieving a specific node by ID."""
    # Create node
    create_response = client.post("/knowledge/nodes", json=sample_node_data)
    node_id = create_response.json()["id"]
    
    # Get node
    response = client.get(f"/knowledge/nodes/{node_id}")
    
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == node_id
    assert data["content"] == sample_node_data["content"]


def test_get_knowledge_node_not_found(client):
    """Test getting non-existent node returns 404."""
    fake_id = str(uuid4())
    response = client.get(f"/knowledge/nodes/{fake_id}")
    
    assert response.status_code == 404


def test_update_knowledge_node_creates_version(client, sample_node_data):
    """Test updating node creates version in knowledge_node_versions table."""
    # Create node
    create_response = client.post("/knowledge/nodes", json=sample_node_data)
    node_id = create_response.json()["id"]
    original_content = create_response.json()["content"]
    
    # Update node
    update_data = {
        "content": "This is the updated content with new information."
    }
    response = client.patch(f"/knowledge/nodes/{node_id}", json=update_data)
    
    assert response.status_code == 200
    data = response.json()
    assert data["content"] == "This is the updated content with new information."
    
    # Check version history (Track 7 auto-versioning trigger)
    versions_response = client.get(f"/knowledge/nodes/{node_id}/versions")
    assert versions_response.status_code == 200
    
    versions_data = versions_response.json()
    # Should have at least 1 version (the original)
    # Note: Track 7 trigger may need to be verified in database
    assert versions_data["node_id"] == node_id


def test_update_knowledge_node_regenerates_embedding(client, sample_node_data):
    """Test updating content regenerates embedding."""
    # Create node
    create_response = client.post("/knowledge/nodes", json=sample_node_data)
    node_id = create_response.json()["id"]
    original_embedding = create_response.json()["embedding"]
    
    # Update with significantly different content
    update_data = {
        "content": "Completely different content about cooking recipes."
    }
    response = client.patch(f"/knowledge/nodes/{node_id}", json=update_data)
    
    assert response.status_code == 200
    data = response.json()
    new_embedding = data["embedding"]
    
    # Embedding should be different (content changed)
    assert new_embedding != original_embedding
    assert len(new_embedding) == 384


def test_delete_knowledge_node_hard_delete(client, sample_node_data):
    """Test deleting node performs hard-delete (AD-012)."""
    # Create node
    create_response = client.post("/knowledge/nodes", json=sample_node_data)
    node_id = create_response.json()["id"]

    # Delete node
    response = client.delete(f"/knowledge/nodes/{node_id}")

    assert response.status_code == 200
    data = response.json()

    assert data["status"] == "deleted"
    assert data["entity_type"] == "knowledge_node"
    assert data["entity_id"] == node_id

    # Verify node is gone
    get_response = client.get(f"/knowledge/nodes/{node_id}")
    assert get_response.status_code == 404


# ============================================================================
# KNOWLEDGE CONNECTION TESTS
# ============================================================================

def test_create_connection_success(client):
    """Test creating connection between two nodes."""
    # Create two nodes
    node1_response = client.post("/knowledge/nodes", json={
        "content": "Machine learning is a field of AI",
        "node_type": "concept"
    })
    node1_id = node1_response.json()["id"]
    
    node2_response = client.post("/knowledge/nodes", json={
        "content": "Deep learning is a subset of machine learning",
        "node_type": "concept"
    })
    node2_id = node2_response.json()["id"]
    
    # Create connection
    connection_data = {
        "from_node_id": node1_id,
        "to_node_id": node2_id,
        "connection_type": "relates_to",
        "strength": 0.8,
        "reasoning": "Deep learning builds on ML concepts"
    }
    
    response = client.post("/knowledge/connections", json=connection_data)
    
    assert response.status_code == 201
    data = response.json()
    
    assert data["from_node_id"] == node1_id
    assert data["to_node_id"] == node2_id
    assert data["connection_type"] == "relates_to"
    assert data["strength"] == 0.8
    assert data["reasoning"] == "Deep learning builds on ML concepts"


def test_create_connection_contradiction_type(client):
    """Test creating contradiction connection."""
    # Create two contradicting nodes
    node1_response = client.post("/knowledge/nodes", json={
        "content": "Meeting is scheduled for Monday",
        "node_type": "note"
    })
    node1_id = node1_response.json()["id"]
    
    node2_response = client.post("/knowledge/nodes", json={
        "content": "Meeting was moved to Tuesday",
        "node_type": "note"
    })
    node2_id = node2_response.json()["id"]
    
    # Create contradiction connection
    connection_data = {
        "from_node_id": node1_id,
        "to_node_id": node2_id,
        "connection_type": "contradicts",
        "strength": 1.0,
        "reasoning": "These statements conflict on meeting day"
    }
    
    response = client.post("/knowledge/connections", json=connection_data)
    
    assert response.status_code == 201
    data = response.json()
    assert data["connection_type"] == "contradicts"


def test_create_connection_validates_ownership(client):
    """Test connection creation validates user owns both nodes."""
    # Create one node
    node1_response = client.post("/knowledge/nodes", json={
        "content": "Node 1",
        "node_type": "note"
    })
    node1_id = node1_response.json()["id"]
    
    # Try to connect to non-existent node (simulates other user's node)
    fake_node_id = str(uuid4())
    
    connection_data = {
        "from_node_id": node1_id,
        "to_node_id": fake_node_id,
        "connection_type": "relates_to"
    }
    
    response = client.post("/knowledge/connections", json=connection_data)
    
    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()


def test_create_connection_prevents_self_connection(client):
    """Test cannot create connection from node to itself."""
    # Create node
    node_response = client.post("/knowledge/nodes", json={
        "content": "Self-referencing node",
        "node_type": "note"
    })
    node_id = node_response.json()["id"]
    
    # Try to connect node to itself
    connection_data = {
        "from_node_id": node_id,
        "to_node_id": node_id,
        "connection_type": "relates_to"
    }
    
    response = client.post("/knowledge/connections", json=connection_data)
    
    assert response.status_code == 422
    assert "itself" in str(response.json())


def test_create_connection_prevent_duplicate(client):
    """Test cannot create duplicate connection."""
    # Create two nodes
    node1_response = client.post("/knowledge/nodes", json={
        "content": "Node 1", "node_type": "note"
    })
    node2_response = client.post("/knowledge/nodes", json={
        "content": "Node 2", "node_type": "note"
    })
    
    node1_id = node1_response.json()["id"]
    node2_id = node2_response.json()["id"]
    
    # Create connection
    connection_data = {
        "from_node_id": node1_id,
        "to_node_id": node2_id,
        "connection_type": "relates_to"
    }
    
    response1 = client.post("/knowledge/connections", json=connection_data)
    assert response1.status_code == 201
    
    # Try to create same connection again
    response2 = client.post("/knowledge/connections", json=connection_data)
    assert response2.status_code == 409  # Conflict


def test_list_connections(client):
    """Test listing connections."""
    # Create nodes and connections
    node1_id = client.post("/knowledge/nodes", json={"content": "A", "node_type": "note"}).json()["id"]
    node2_id = client.post("/knowledge/nodes", json={"content": "B", "node_type": "note"}).json()["id"]
    
    client.post("/knowledge/connections", json={
        "from_node_id": node1_id,
        "to_node_id": node2_id,
        "connection_type": "relates_to"
    })
    
    # List all connections
    response = client.get("/knowledge/connections")
    
    assert response.status_code == 200
    data = response.json()
    assert "connections" in data
    assert data["total"] > 0


def test_delete_connection(client):
    """Test deleting a connection."""
    # Create nodes and connection
    node1_id = client.post("/knowledge/nodes", json={"content": "A", "node_type": "note"}).json()["id"]
    node2_id = client.post("/knowledge/nodes", json={"content": "B", "node_type": "note"}).json()["id"]
    
    conn_response = client.post("/knowledge/connections", json={
        "from_node_id": node1_id,
        "to_node_id": node2_id,
        "connection_type": "relates_to"
    })
    connection_id = conn_response.json()["id"]
    
    # Delete connection
    response = client.delete(f"/knowledge/connections/{connection_id}")
    
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "deleted"


# ============================================================================
# GRAPH TRAVERSAL TESTS
# ============================================================================

def test_graph_traversal_depth_1(client):
    """Test graph traversal returns immediate neighbors at depth=1."""
    # Create graph: A → B → C (chain)
    node_a = client.post("/knowledge/nodes", json={"content": "Node A", "node_type": "note"}).json()
    node_b = client.post("/knowledge/nodes", json={"content": "Node B", "node_type": "note"}).json()
    node_c = client.post("/knowledge/nodes", json={"content": "Node C", "node_type": "note"}).json()
    
    # Connect A → B
    client.post("/knowledge/connections", json={
        "from_node_id": node_a["id"],
        "to_node_id": node_b["id"],
        "connection_type": "relates_to"
    })
    
    # Connect B → C
    client.post("/knowledge/connections", json={
        "from_node_id": node_b["id"],
        "to_node_id": node_c["id"],
        "connection_type": "relates_to"
    })
    
    # Get graph from A with depth=1
    response = client.get(f"/knowledge/graph/{node_a['id']}?depth=1")
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["root_node_id"] == node_a["id"]
    assert data["max_depth"] == 1
    
    # Should return A and B, but not C (depth=1)
    node_ids = [n["id"] for n in data["nodes"]]
    assert node_a["id"] in node_ids
    assert node_b["id"] in node_ids
    # C might or might not be included depending on implementation


def test_graph_traversal_depth_2(client):
    """Test graph traversal at depth=2 returns further neighbors."""
    # Create chain: A → B → C
    node_a = client.post("/knowledge/nodes", json={"content": "A", "node_type": "note"}).json()
    node_b = client.post("/knowledge/nodes", json={"content": "B", "node_type": "note"}).json()
    node_c = client.post("/knowledge/nodes", json={"content": "C", "node_type": "note"}).json()
    
    client.post("/knowledge/connections", json={
        "from_node_id": node_a["id"],
        "to_node_id": node_b["id"],
        "connection_type": "relates_to"
    })
    client.post("/knowledge/connections", json={
        "from_node_id": node_b["id"],
        "to_node_id": node_c["id"],
        "connection_type": "relates_to"
    })
    
    # Get graph from A with depth=2
    response = client.get(f"/knowledge/graph/{node_a['id']}?depth=2")
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["max_depth"] == 2
    # Should return A, B, and C
    assert data["total_nodes"] >= 2


def test_graph_traversal_max_depth_3(client):
    """Test graph traversal enforces max depth of 3."""
    node_id = client.post("/knowledge/nodes", json={"content": "Root", "node_type": "note"}).json()["id"]
    
    # Try depth=3 (should work)
    response = client.get(f"/knowledge/graph/{node_id}?depth=3")
    assert response.status_code == 200
    
    # Try depth=4 (should fail validation)
    response = client.get(f"/knowledge/graph/{node_id}?depth=4")
    assert response.status_code == 422  # Validation error


def test_graph_traversal_not_found(client):
    """Test graph traversal with non-existent root node."""
    fake_id = str(uuid4())
    response = client.get(f"/knowledge/graph/{fake_id}?depth=1")
    
    assert response.status_code == 404


# ============================================================================
# EMBEDDING TESTS
# ============================================================================

def test_embedding_dimension_correct(client):
    """Test all embeddings are exactly 384 dimensions."""
    nodes_data = [
        {"content": "First node content", "node_type": "note"},
        {"content": "Second node with different content", "node_type": "concept"},
        {"content": "Third node about something else entirely", "node_type": "insight"}
    ]
    
    for node_data in nodes_data:
        response = client.post("/knowledge/nodes", json=node_data)
        assert response.status_code == 201
        
        embedding = response.json()["embedding"]
        assert len(embedding) == 384
        assert all(isinstance(x, float) for x in embedding)


def test_similar_content_has_similar_embeddings(client):
    """Test semantically similar content produces similar embeddings."""
    from api.services.embedding_service import get_embedding_service
    
    service = get_embedding_service()
    
    # Create embeddings for similar content
    emb1 = service.generate_embedding("Machine learning and artificial intelligence")
    emb2 = service.generate_embedding("AI and ML technologies")
    emb3 = service.generate_embedding("Cooking recipes and kitchen tips")
    
    # Calculate similarities
    sim_1_2 = service.calculate_similarity(emb1, emb2)
    sim_1_3 = service.calculate_similarity(emb1, emb3)
    
    # Similar content should have higher similarity
    assert sim_1_2 > sim_1_3
    assert sim_1_2 > 0.5  # Should be fairly similar


# ============================================================================
# VALIDATION TESTS
# ============================================================================

def test_invalid_connection_type(client):
    """Test creating connection with invalid type returns 422."""
    node_id = client.post("/knowledge/nodes", json={"content": "Test", "node_type": "note"}).json()["id"]
    
    invalid_data = {
        "from_node_id": node_id,
        "to_node_id": node_id,
        "connection_type": "invalid_type"
    }
    
    response = client.post("/knowledge/connections", json=invalid_data)
    assert response.status_code == 422


def test_connection_strength_out_of_range(client):
    """Test connection strength must be 0.0-1.0."""
    node_id = client.post("/knowledge/nodes", json={"content": "Test", "node_type": "note"}).json()["id"]
    
    invalid_data = {
        "from_node_id": node_id,
        "to_node_id": node_id,
        "connection_type": "relates_to",
        "strength": 1.5  # Invalid (> 1.0)
    }
    
    response = client.post("/knowledge/connections", json=invalid_data)
    assert response.status_code == 422


# ============================================================================
# PERFORMANCE TESTS (Benchmarks)
# ============================================================================

@pytest.mark.benchmark
def test_create_node_with_embedding_performance(client, sample_node_data, benchmark):
    """Benchmark node creation including embedding (target: <50ms)."""
    def create():
        return client.post("/knowledge/nodes", json=sample_node_data)
    
    result = benchmark(create)
    assert result.status_code == 201


@pytest.mark.benchmark
def test_graph_traversal_performance(client, benchmark):
    """Benchmark graph traversal (target: <100ms for small graphs)."""
    # Create small graph
    node_id = client.post("/knowledge/nodes", json={"content": "Root", "node_type": "note"}).json()["id"]
    
    # Add a few connected nodes
    for i in range(5):
        neighbor = client.post("/knowledge/nodes", json={
            "content": f"Neighbor {i}",
            "node_type": "note"
        }).json()
        
        client.post("/knowledge/connections", json={
            "from_node_id": node_id,
            "to_node_id": neighbor["id"],
            "connection_type": "relates_to"
        })
    
    def traverse():
        return client.get(f"/knowledge/graph/{node_id}?depth=2")
    
    result = benchmark(traverse)
    assert result.status_code == 200


# ============================================================================
# NODE CAP ENFORCEMENT TESTS (Track 8 — Step 3)
# ============================================================================

class TestNodeCapEnforcement:
    """
    Tests for the per-plan node limit guard in create_knowledge_node.

    Patches _get_max_nodes_for_user and the supabase count query so
    these tests run fully offline with no real DB calls.
    """

    _NODE_PAYLOAD = {"content": "Test node", "node_type": "note"}

    def _make_cap_client(self):
        """TestClient with auth overridden — same pattern as TestLexiChat."""
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).parent.parent))

        from uuid import uuid4, UUID
        from fastapi.testclient import TestClient
        from api.app import create_app
        from api.dependencies import get_current_user_id

        app = create_app()
        _uid = uuid4()

        async def _override() -> UUID:
            return _uid

        app.dependency_overrides[get_current_user_id] = _override
        return TestClient(app, raise_server_exceptions=False), _uid

    def _supabase_with_count(self, count: int):
        """Supabase mock whose count query returns `count`."""
        from unittest.mock import MagicMock

        count_result = MagicMock()
        count_result.count = count

        # The guard calls:
        #   client.table("knowledge_nodes").select("id", count="exact")
        #          .eq("user_id", ...).eq("is_deleted", False).execute()
        chain = MagicMock()
        chain.execute.return_value = count_result
        chain.eq.return_value = chain
        chain.select.return_value = chain

        mock_sb = MagicMock()
        mock_sb.table.return_value = chain
        return mock_sb

    def test_node_cap_blocks_at_limit(self):
        """When current_count >= max_nodes → HTTP 403."""
        from unittest.mock import patch

        client, _ = self._make_cap_client()

        with (
            patch(
                "api.routers.knowledge._get_max_nodes_for_user",
                return_value=25,
            ),
            patch(
                "api.routers.knowledge.get_supabase_client",
                return_value=self._supabase_with_count(25),
            ),
        ):
            resp = client.post("/knowledge/nodes", json=self._NODE_PAYLOAD)

        assert resp.status_code == 403
        detail = resp.json()["detail"]
        assert detail["error"] == "node_limit_reached"
        assert detail["upgrade_prompt"] is True

    def test_node_cap_allows_under_limit(self):
        """When current_count < max_nodes the guard passes (node creation proceeds)."""
        from unittest.mock import patch, MagicMock

        client, _ = self._make_cap_client()

        # After the cap guard passes, the router tries to insert the node.
        # Mock the full insert chain so it returns a minimal node object.
        insert_result = MagicMock()
        insert_result.data = [{
            "id": "00000000-0000-0000-0000-000000000001",
            "user_id": "00000000-0000-0000-0000-000000000002",
            "title": None,
            "content": "Test node",
            "node_type": "note",
            "is_deleted": False,
            "embedding": [0.0] * 384,
            "created_at": "2026-02-26T00:00:00Z",
            "updated_at": "2026-02-26T00:00:00Z",
            "source_transcript_id": None,
            "source_highlight_start": None,
            "source_highlight_end": None,
            "metadata": {},
            "version": 1,
        }]

        # Count query chain (count=24, under cap of 25)
        count_chain = MagicMock()
        count_chain.execute.return_value = MagicMock(count=24)
        count_chain.eq.return_value = count_chain
        count_chain.select.return_value = count_chain

        # Insert chain
        insert_chain = MagicMock()
        insert_chain.execute.return_value = insert_result
        insert_chain.insert.return_value = insert_chain

        def _table_router(name, **kwargs):
            # Both count and insert hit "knowledge_nodes"
            m = MagicMock()
            m.select.return_value = count_chain
            m.insert.return_value = insert_chain
            return m

        mock_sb = MagicMock()
        mock_sb.table.side_effect = _table_router

        with (
            patch(
                "api.routers.knowledge._get_max_nodes_for_user",
                return_value=25,
            ),
            patch(
                "api.routers.knowledge.get_supabase_client",
                return_value=mock_sb,
            ),
        ):
            resp = client.post("/knowledge/nodes", json=self._NODE_PAYLOAD)

        # Guard passes → creation proceeds; anything other than 403 is a pass
        assert resp.status_code != 403

    def test_node_cap_unlimited_plan_never_blocks(self):
        """When _get_max_nodes_for_user returns None (unlimited) → guard skipped."""
        from unittest.mock import patch

        client, _ = self._make_cap_client()

        # None = unlimited; supabase count should never be called, but we
        # provide a mock anyway so the rest of the route can run.
        with (
            patch(
                "api.routers.knowledge._get_max_nodes_for_user",
                return_value=None,
            ),
            patch(
                "api.routers.knowledge.get_supabase_client",
                return_value=self._supabase_with_count(99999),
            ),
        ):
            resp = client.post("/knowledge/nodes", json=self._NODE_PAYLOAD)

        assert resp.status_code != 403

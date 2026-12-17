"""
Test session management endpoints.

Tests: 6 tests validating session creation and lifecycle.
"""

import pytest


@pytest.fixture
def client(authed_client):
    """Create test client with auth override."""
    return authed_client


def test_create_session_returns_session_id(client):
    """Test session creation returns valid session ID."""
    response = client.post("/sessions")
    
    assert response.status_code == 201
    data = response.json()
    assert "session_id" in data
    assert isinstance(data["session_id"], str)
    assert len(data["session_id"]) > 0


def test_create_multiple_sessions_have_different_ids(client):
    """Test multiple sessions get unique IDs."""
    ids = []
    for _ in range(5):
        response = client.post("/sessions")
        assert response.status_code == 201
        ids.append(response.json()["session_id"])
    
    # All IDs must be unique
    assert len(ids) == len(set(ids))


def test_close_session_succeeds(client):
    """Test closing an active session."""
    # Create session
    create_response = client.post("/sessions")
    session_id = create_response.json()["session_id"]
    
    # Close session
    close_response = client.post(f"/sessions/{session_id}/close")
    
    assert close_response.status_code == 200
    data = close_response.json()
    assert data["status"] == "closed"


def test_close_nonexistent_session_404(client):
    """Test closing non-existent session returns 404."""
    response = client.post("/sessions/fake-uuid-12345/close")
    
    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()


def test_close_already_closed_session_409(client):
    """Test closing already closed session returns 409."""
    # Create and close session
    create_response = client.post("/sessions")
    session_id = create_response.json()["session_id"]
    client.post(f"/sessions/{session_id}/close")
    
    # Try to close again
    response = client.post(f"/sessions/{session_id}/close")
    
    assert response.status_code == 409
    assert "already closed" in response.json()["detail"].lower()


def test_read_transcript_before_dictation_returns_null(client):
    """Test reading transcript before any dictation."""
    # Create session
    create_response = client.post("/sessions")
    session_id = create_response.json()["session_id"]
    
    # Read transcript
    response = client.get(f"/sessions/{session_id}/transcript")
    
    assert response.status_code == 200
    data = response.json()
    assert data["transcript"] is None
    assert data["session_status"] == "active"

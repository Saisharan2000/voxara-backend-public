"""
Test transcript reading endpoint.

Tests: 4 tests validating transcript retrieval via REST.
"""

import pytest
from core.transcript.models import TranscriptSegment
from api.dependencies import get_session_manager


@pytest.fixture
def client(authed_client):
    """Create test client with auth override."""
    return authed_client


@pytest.fixture
def session_id(client):
    """Create a test session."""
    response = client.post("/sessions")
    return response.json()["session_id"]


@pytest.fixture
def session_with_transcript(session_id):
    """Create a session with transcript content."""
    manager = get_session_manager()
    service = manager.get_transcript_service(session_id)
    
    # Create transcript with text
    transcript = service.create_from_text("Hello world.")
    manager.update_transcript(session_id, transcript)
    
    return session_id


def test_get_transcript_returns_current_state(client, session_with_transcript):
    """Test reading transcript returns current state."""
    response = client.get(
        f"/sessions/{session_with_transcript}/transcript"
    )
    
    assert response.status_code == 200
    data = response.json()
    assert "transcript" in data
    assert "version" in data
    assert "session_status" in data
    assert data["session_status"] == "active"
    assert data["transcript"] is not None


def test_get_transcript_before_dictation_returns_null(client, session_id):
    """Test reading transcript before any dictation."""
    response = client.get(f"/sessions/{session_id}/transcript")
    
    assert response.status_code == 200
    data = response.json()
    assert data["transcript"] is None
    assert data["version"] is None
    assert data["session_status"] == "active"


def test_get_transcript_on_closed_session_succeeds(client, session_with_transcript):
    """Test reading transcript on closed session still works."""
    # Close session
    client.post(f"/sessions/{session_with_transcript}/close")
    
    # Read transcript
    response = client.get(
        f"/sessions/{session_with_transcript}/transcript"
    )
    
    assert response.status_code == 200
    data = response.json()
    assert data["session_status"] == "closed"
    assert data["transcript"] is not None


def test_get_transcript_on_nonexistent_session_404(client):
    """Test reading transcript from non-existent session returns 404."""
    response = client.get("/sessions/fake-uuid-123/transcript")
    
    assert response.status_code == 404

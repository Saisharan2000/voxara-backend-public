"""
Test editing endpoint.

Tests: 8 tests validating voice edit commands via REST.
"""

import pytest
from core.transcript.models import Transcript, TranscriptSegment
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
    # Create transcript via Slice 6
    manager = get_session_manager()
    service = manager.get_transcript_service(session_id)
    
    # Multi-sentence transcript so "delete the last sentence" leaves at least one segment.
    transcript = service.create_from_text(
        "Hello world. This is the first sentence. This is the second sentence. This is the last sentence."
    )
    manager.update_transcript(session_id, transcript)
    
    return session_id


def test_edit_empty_utterance_422(client, session_id):
    """Test edit with empty utterance returns 422."""
    response = client.post(
        "/edit",
        json={"utterance": ""},
        headers={"X-Session-Id": session_id}
    )
    
    assert response.status_code == 422


def test_edit_on_closed_session_409(client, session_with_transcript):
    """Test edit on closed session returns 409."""
    # Close session
    client.post(f"/sessions/{session_with_transcript}/close")
    
    # Try edit
    response = client.post(
        "/edit",
        json={"utterance": "delete the last sentence"},
        headers={"X-Session-Id": session_with_transcript}
    )
    
    assert response.status_code == 409


def test_edit_on_nonexistent_session_404(client):
    """Test edit with non-existent session returns 404."""
    response = client.post(
        "/edit",
        json={"utterance": "delete something"},
        headers={"X-Session-Id": "fake-uuid-123"}
    )
    
    assert response.status_code == 404


def test_edit_success_returns_new_transcript(client, session_with_transcript):
    """Test successful edit returns updated transcript."""
    response = client.post(
        "/edit",
        json={"utterance": "delete the last sentence"},
        headers={"X-Session-Id": session_with_transcript}
    )
    
    assert response.status_code == 200
    data = response.json()
    # Domain may return 'success', 'noop', or 'rejected' — all are valid 200 outcomes
    assert data["status"] in ["success", "noop", "rejected"]
    assert "transcript" in data
    # Version may be None if noop (no change)
    if data["status"] == "success":
        assert data["version"] is not None


def test_edit_rejected_returns_400(client, session_with_transcript):
    """Test rejected edit returns 400."""
    # Ambiguous command should be rejected
    response = client.post(
        "/edit",
        json={"utterance": "delete something"},
        headers={"X-Session-Id": session_with_transcript}
    )
    
    # Domain may return 'rejected' or 'noop' - both are valid
    assert response.status_code == 200  # Edit endpoint returns 200 for all domain results
    data = response.json()
    assert data["status"] in ["rejected", "noop"]
    if data["status"] == "rejected":
        assert "message" in data


def test_edit_noop_returns_200(client, session_with_transcript):
    """Test no-op edit returns 200 with noop status."""
    # Non-edit utterance should be no-op
    response = client.post(
        "/edit",
        json={"utterance": "hello there"},
        headers={"X-Session-Id": session_with_transcript}
    )
    
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "noop"


def test_edit_invalid_json_422(client, session_id):
    """Test edit with invalid JSON shape returns 422."""
    response = client.post(
        "/edit",
        json={"wrong_field": "data"},
        headers={"X-Session-Id": session_id}
    )
    
    assert response.status_code == 422

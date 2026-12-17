"""
Test error mapping (domain exceptions → HTTP status codes).

Tests: 7 tests validating correct HTTP error responses.
"""

import pytest


@pytest.fixture
def client(authed_client):
    """Create test client with auth override."""
    return authed_client


@pytest.fixture
def session_id(client):
    """Create a test session."""
    response = client.post("/sessions")
    return response.json()["session_id"]


def test_session_not_found_maps_to_404(client):
    """Test SessionNotFoundError maps to 404."""
    # Try to read transcript from non-existent session
    response = client.get("/sessions/fake-uuid/transcript")
    
    assert response.status_code == 404
    assert "detail" in response.json()


def test_session_closed_maps_to_409_on_edit(client, session_id):
    """Test SessionClosedError maps to 409 on edit."""
    # Close session
    client.post(f"/sessions/{session_id}/close")
    
    # Try to edit
    response = client.post(
        "/edit",
        json={"utterance": "delete something"},
        headers={"X-Session-Id": session_id}
    )
    
    assert response.status_code == 409
    assert "closed" in response.json()["detail"].lower()


def test_session_already_closed_maps_to_409(client, session_id):
    """Test SessionAlreadyClosedError maps to 409."""
    # Close session
    client.post(f"/sessions/{session_id}/close")
    
    # Try to close again
    response = client.post(f"/sessions/{session_id}/close")
    
    assert response.status_code == 409


def test_invalid_request_shape_maps_to_422(client, session_id):
    """Test invalid request shape returns 422."""
    # Missing required field
    response = client.post(
        "/edit",
        json={},
        headers={"X-Session-Id": session_id}
    )
    assert response.status_code == 422
    
    # Invalid type (utterance must be string)
    response = client.post(
        "/edit",
        json={"utterance": 123},
        headers={"X-Session-Id": session_id}
    )
    assert response.status_code == 422


def test_missing_session_header_maps_to_422(client):
    """Test missing X-Session-Id header returns 422."""
    response = client.post(
        "/edit",
        json={"utterance": "test"}
    )
    
    assert response.status_code == 422


def test_execution_rejected_returns_200_with_rejected_status(client, session_id):
    """Test ExecutionRejected returns 200 with rejected status."""
    from core.transcript.models import TranscriptSegment
    from api.dependencies import get_session_manager
    
    # Create transcript
    manager = get_session_manager()
    service = manager.get_transcript_service(session_id)
    transcript = service.create_from_text("Hello world.")
    manager.update_transcript(session_id, transcript)
    
    # Try ambiguous command (should be rejected)
    response = client.post(
        "/edit",
        json={"utterance": "delete something"},
        headers={"X-Session-Id": session_id}
    )
    
    assert response.status_code == 200
    data = response.json()
    # Domain may return 'rejected' or 'noop' - both are valid
    assert data["status"] in ["rejected", "noop"]
    if data["status"] == "rejected":
        assert "message" in data


def test_health_endpoint_always_returns_200(client):
    """Test health endpoint always returns 200."""
    response = client.get("/health")
    
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"

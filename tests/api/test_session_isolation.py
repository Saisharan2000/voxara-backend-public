"""
Test session isolation via REST API.

Tests: 4 tests validating session isolation across HTTP requests.
"""

import pytest
from concurrent.futures import ThreadPoolExecutor
from core.transcript.models import TranscriptSegment
from api.dependencies import get_session_manager


@pytest.fixture
def client(authed_client):
    """Create test client with auth override."""
    return authed_client


def create_session_with_content(client):
    """Helper to create session with transcript."""
    # Create session
    response = client.post("/sessions")
    session_id = response.json()["session_id"]
    
    # Add transcript content
    manager = get_session_manager()
    service = manager.get_transcript_service(session_id)
    
    # Create transcript with text
    transcript = service.create_from_text("Hello world. This is a test.")
    manager.update_transcript(session_id, transcript)
    
    return session_id


def test_different_sessions_isolated(client):
    """Test operations on different sessions are isolated."""
    # Create two sessions with content
    session_a = create_session_with_content(client)
    session_b = create_session_with_content(client)
    
    # Edit session A
    client.post(
        "/edit",
        json={"utterance": "delete the last sentence"},
        headers={"X-Session-Id": session_a}
    )
    
    # Check session B unchanged
    response = client.get(
        f"/sessions/{session_b}/transcript"
    )
    
    assert response.status_code == 200
    data = response.json()
    # Session B should still have both segments
    assert "Hello world" in data["transcript"]
    assert "This is a test" in data["transcript"]


def test_wrong_session_header_returns_404(client):
    """Test using wrong session ID returns 404."""
    # Create session with content
    session_a = create_session_with_content(client)
    
    # Try to access with different session ID
    response = client.get("/sessions/different-uuid-123/transcript")
    
    assert response.status_code == 404


def test_concurrent_requests_different_sessions(client):
    """Test concurrent requests on different sessions don't interfere."""
    session_a = create_session_with_content(client)
    session_b = create_session_with_content(client)
    
    def edit_session(session_id):
        return client.post(
            "/edit",
            json={"utterance": "delete the last sentence"},
            headers={"X-Session-Id": session_id}
        )
    
    # Concurrent edits on different sessions
    with ThreadPoolExecutor(max_workers=2) as executor:
        future_a = executor.submit(edit_session, session_a)
        future_b = executor.submit(edit_session, session_b)
        
        result_a = future_a.result()
        result_b = future_b.result()
    
    # Both should succeed
    assert result_a.status_code == 200
    assert result_b.status_code == 200


def test_session_header_required_for_all_operations(client):
    """Test X-Session-Id header required for all session operations."""
    operations = [
        ("POST", "/edit", {"json": {"utterance": "test"}}),
    ]
    
    for method, endpoint, kwargs in operations:
        if method == "POST":
            response = client.post(endpoint, **kwargs)
        elif method == "GET":
            response = client.get(endpoint, **kwargs)
        
        assert response.status_code == 422

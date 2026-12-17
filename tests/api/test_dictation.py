"""
Test dictation endpoint.

Tests: 5 tests validating audio → transcript conversion via REST.
"""

import pytest
import base64
from unittest.mock import patch
from uuid import UUID
from fastapi.testclient import TestClient
from api.app import create_app
from api.middleware.auth import get_current_user
from api.dependencies import get_current_user_id
from tests.api.conftest import _make_allow_decision

# Fixed test user UUID used across all tests in this module
_TEST_USER_UUID = UUID("cccccccc-dddd-eeee-ffff-000000000001")


@pytest.fixture
def client():
    """Create test client with auth + entitlement gate bypassed."""
    app = create_app()

    class _DualUser:
        """Supports both attribute (current_user.user_id) and item (current_user["user_id"]) access."""
        user_id = str(_TEST_USER_UUID)
        email = "test@example.com"
        def __getitem__(self, key): return getattr(self, key)

    app.dependency_overrides[get_current_user] = _DualUser
    app.dependency_overrides[get_current_user_id] = lambda: _TEST_USER_UUID

    with patch("api.entitlements.feature_gate.gate_feature", return_value=_make_allow_decision()):
        yield TestClient(app)

    app.dependency_overrides.clear()

    app.dependency_overrides.clear()


@pytest.fixture
def session_id(client):
    """Create a test session."""
    response = client.post("/sessions")
    return response.json()["session_id"]


def test_dictation_requires_session_header(client):
    """Test dictation endpoint requires X-Session-Id header."""
    # Create minimal audio data (base64)
    fake_audio = base64.b64encode(b"fake audio data").decode()
    
    response = client.post(
        "/dictation",
        json={"audio_base64": fake_audio}
    )
    
    assert response.status_code == 422  # Unprocessable Entity (missing header)


def test_dictation_on_closed_session_409(client, session_id):
    """Test dictation on closed session returns 409."""
    # Close session
    client.post(f"/sessions/{session_id}/close")
    
    # Try dictation
    fake_audio = base64.b64encode(b"fake audio data").decode()
    response = client.post(
        "/dictation",
        json={"audio_base64": fake_audio},
        headers={"X-Session-Id": session_id}
    )
    
    assert response.status_code == 409
    assert "closed" in response.json()["detail"].lower()


def test_dictation_on_nonexistent_session_404(client):
    """Test dictation with non-existent session returns 404."""
    fake_audio = base64.b64encode(b"fake audio data").decode()
    
    response = client.post(
        "/dictation",
        json={"audio_base64": fake_audio},
        headers={"X-Session-Id": "fake-uuid-123"}
    )
    
    assert response.status_code == 404


def test_dictation_empty_audio_422(client, session_id):
    """Test dictation with empty audio data returns 422."""
    response = client.post(
        "/dictation",
        json={"audio_base64": ""},
        headers={"X-Session-Id": session_id}
    )
    
    assert response.status_code == 422


def test_dictation_invalid_json_422(client, session_id):
    """Test dictation with invalid JSON shape returns 422."""
    response = client.post(
        "/dictation",
        json={"wrong_field": "data"},
        headers={"X-Session-Id": session_id}
    )
    
    assert response.status_code == 422

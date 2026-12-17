"""
Track 18 Phase 18.3: Smoke Tests

Minimal happy-path checks that confirm the system is alive after a deploy.
Target: < 10 tests, < 60 seconds total runtime.

Tests skip gracefully when external services (Supabase, Deepgram) are not
configured in the environment so the suite is always safe to run locally.

Run:
    pytest tests/smoke/ -v --timeout=60
"""

import json
import os
import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, MagicMock, patch


# ---------------------------------------------------------------------------
# Shared app fixture (module-scoped: create once, reuse across all tests)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def app():
    from api.app import create_app
    return create_app()


@pytest.fixture(scope="module")
def client(app):
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------------------
# S1: Health endpoint
# ---------------------------------------------------------------------------

def test_health_returns_200(client):
    """SC18.3.1 — GET /health → 200 with status:ok."""
    r = client.get("/health")
    assert r.status_code == 200, f"Expected 200, got {r.status_code}: {r.text}"
    body = r.json()
    assert body.get("status") == "ok", f"Unexpected health body: {body}"


# ---------------------------------------------------------------------------
# S2–S4: Auth-gated endpoints return 401 without a token
# ---------------------------------------------------------------------------

def test_auth_profile_requires_bearer(client):
    """SC18.3.2 — GET /api/auth/profile without token → 401."""
    r = client.get("/api/auth/profile")
    assert r.status_code == 401, f"Expected 401, got {r.status_code}"


def test_billing_status_requires_bearer(client):
    """SC18.3.3 — GET /billing/status without token → 401."""
    r = client.get("/billing/status")
    assert r.status_code == 401, f"Expected 401, got {r.status_code}"


def test_sessions_creates_session(app):
    """SC18.3.4 — POST /sessions → 201 with session_id (auth required since Phase 2)."""
    from uuid import UUID
    from api.dependencies import get_current_user_id

    _TEST_UUID = UUID("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")
    app.dependency_overrides[get_current_user_id] = lambda: _TEST_UUID
    try:
        with TestClient(app) as c:
            r = c.post("/sessions")
        assert r.status_code == 201, f"Expected 201, got {r.status_code}: {r.text}"
        body = r.json()
        assert "session_id" in body, f"Expected session_id in response: {body}"
    finally:
        app.dependency_overrides.pop(get_current_user_id, None)


# ---------------------------------------------------------------------------
# S5: Auth login with bad credentials (no real Supabase call needed)
# ---------------------------------------------------------------------------

def test_auth_login_invalid_creds_not_200(client):
    """SC18.3.5 — POST /api/auth/login with invalid credentials must NOT return 200."""
    r = client.post(
        "/api/auth/login",
        json={"email": "definitely-not-a-user@smoke-test.invalid", "password": "wrongpassword"},
    )
    assert r.status_code != 200, (
        f"Login with invalid creds should not return 200, got {r.status_code}"
    )


# ---------------------------------------------------------------------------
# S6: WebSocket /ws/transcribe — connect + receive PONG + disconnect
# ---------------------------------------------------------------------------

def test_websocket_pong_on_connect(app):
    """
    SC18.3.6 — WebSocket handshake + init message → pong received.
    Auth, session manager, and Deepgram engine are all mocked.
    """
    # Mock the persistent session manager so no DB call is made
    mock_psm = MagicMock()
    mock_psm.get_session.side_effect = Exception("No such session")
    mock_psm.create_session.return_value = MagicMock(session_id="session-smoke-test")
    mock_psm.close_session = MagicMock()

    with (
        # authenticate_websocket takes a token string and returns user_id string
        patch("api.routers.streaming.authenticate_websocket", new_callable=AsyncMock, return_value="user-smoke-test"),
        patch("api.routers.streaming._persistent_session_manager", mock_psm),
        # websocket_handler is a long-running coroutine; mock it to return immediately
        patch("api.routers.streaming.websocket_handler", new_callable=AsyncMock, return_value=None),
        # gate_feature does a DB lookup — bypass it entirely in smoke tests
        patch("api.routers.streaming.gate_feature", return_value=MagicMock()),
    ):
        with TestClient(app) as c:
            with c.websocket_connect("/ws/transcribe") as ws:
                ws.send_text(json.dumps({
                    "type": "init",
                    "session_id": "session-smoke-test",
                    "token": "smoke-test-token",
                }))
                msg = ws.receive_text()
                data = json.loads(msg)
                # Router sends lowercase "pong" after successful auth
                assert data.get("type") == "pong", (
                    f"Expected pong response to init, got: {data}"
                )

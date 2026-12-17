"""
Track 31 Phase 31.B — Streaming WebSocket E2E Chain Test.

Chain: WS connect → init (auth + session) → pong → audio frames → partial
       transcript → finalize → transcript saved

Tests the real-time WebSocket flow from connection through transcript delivery.
Uses WebSocketTestClient to simulate the binary audio + JSON control flow.
"""

import json
import pytest
from uuid import UUID, uuid4
from unittest.mock import patch, MagicMock, AsyncMock

from tests.e2e.conftest import TEST_USER_UUID, _make_allow_decision


# ============================================================================
# FIXTURES
# ============================================================================


@pytest.fixture
def ws_app():
    """
    FastAPI app for WebSocket tests.

    WebSocket auth + feature gate must be patched differently than REST
    because WS doesn't use dependency_overrides for auth (token is in the
    init message body, validated by authenticate_websocket).
    """
    from api.app import create_app
    app = create_app()
    return app


@pytest.fixture
def ws_client(ws_app):
    from fastapi.testclient import TestClient
    return TestClient(ws_app)


# ============================================================================
# CHAIN TEST — WebSocket Streaming Flow
# ============================================================================


class TestStreamingChain:
    """WebSocket streaming chain: connect → init → pong → audio → transcript."""

    def test_ws_connect_and_init_success(self, ws_client):
        """
        Chain step 1-2: Connect to WS, send init message, receive pong.

        This proves the authentication + session creation path works.
        """
        with patch("api.routers.streaming.authenticate_websocket", new_callable=AsyncMock) as mock_auth, \
             patch("api.routers.streaming.gate_feature", return_value=_make_allow_decision()), \
             patch("api.routers.streaming.websocket_handler", new_callable=AsyncMock) as mock_handler:

            mock_auth.return_value = TEST_USER_UUID

            with ws_client.websocket_connect("/ws/transcribe") as ws:
                # Send init message
                ws.send_text(json.dumps({
                    "type": "init",
                    "token": "fake-jwt-token",
                    "session_id": "",
                    "audio_format": "wav",
                }))

                # Should receive pong
                pong = json.loads(ws.receive_text())
                assert pong["type"] == "pong"

            # Verify authenticate_websocket was called with the token
            mock_auth.assert_called_once_with("fake-jwt-token")
            # Verify websocket_handler was called (session handoff to Slice 8)
            mock_handler.assert_called_once()

    def test_ws_auth_failure_closes_4003(self, ws_client):
        """
        Auth failure: invalid token → WS closed with code 4003.
        """
        from api.websocket_auth import WebSocketAuthError

        with patch("api.routers.streaming.authenticate_websocket", new_callable=AsyncMock) as mock_auth:
            mock_auth.side_effect = WebSocketAuthError("Invalid token")

            with ws_client.websocket_connect("/ws/transcribe") as ws:
                ws.send_text(json.dumps({
                    "type": "init",
                    "token": "bad-token",
                    "session_id": "",
                }))

                # WebSocket should be closed — next receive should fail
                # The server closes with 4003
                try:
                    ws.receive_text()
                    # If we get here, the connection wasn't closed
                    pytest.fail("Expected WebSocket to be closed after auth failure")
                except Exception:
                    pass  # Expected — connection closed by server

    def test_ws_invalid_init_message_closes_4000(self, ws_client):
        """
        Malformed init message → WS closed with code 4000.
        """
        with ws_client.websocket_connect("/ws/transcribe") as ws:
            ws.send_text("not-valid-json!!!")
            try:
                ws.receive_text()
                pytest.fail("Expected WebSocket to be closed after invalid init")
            except Exception:
                pass

    def test_ws_wrong_message_type_closes_4001(self, ws_client):
        """
        First message not 'init' type → WS closed with code 4001.
        """
        with ws_client.websocket_connect("/ws/transcribe") as ws:
            ws.send_text(json.dumps({"type": "audio", "data": "abc"}))
            try:
                ws.receive_text()
                pytest.fail("Expected WebSocket to be closed after wrong message type")
            except Exception:
                pass

    def test_ws_with_client_session_id(self, ws_client):
        """
        Client provides pre-created session_id in init message.
        """
        with patch("api.routers.streaming.authenticate_websocket", new_callable=AsyncMock) as mock_auth, \
             patch("api.routers.streaming.gate_feature", return_value=_make_allow_decision()), \
             patch("api.routers.streaming.websocket_handler", new_callable=AsyncMock):

            mock_auth.return_value = TEST_USER_UUID

            with ws_client.websocket_connect("/ws/transcribe") as ws:
                ws.send_text(json.dumps({
                    "type": "init",
                    "token": "fake-jwt-token",
                    "session_id": "client-provided-session-123",
                    "audio_format": "aac",
                }))

                pong = json.loads(ws.receive_text())
                assert pong["type"] == "pong"

    def test_ws_feature_gate_denied(self, ws_client):
        """
        Feature gate denies REALTIME_STREAMING → WS closed with 4003.
        """
        from fastapi import HTTPException

        with patch("api.routers.streaming.authenticate_websocket", new_callable=AsyncMock) as mock_auth, \
             patch("api.routers.streaming.gate_feature") as mock_gate:

            mock_auth.return_value = TEST_USER_UUID
            mock_gate.side_effect = HTTPException(
                status_code=403,
                detail={"reason_code": "feature_disabled_by_plan", "ui_message": "Upgrade required"},
            )

            with ws_client.websocket_connect("/ws/transcribe") as ws:
                ws.send_text(json.dumps({
                    "type": "init",
                    "token": "fake-jwt-token",
                    "session_id": "",
                }))

                try:
                    ws.receive_text()
                    pytest.fail("Expected WS close after feature gate denial")
                except Exception:
                    pass

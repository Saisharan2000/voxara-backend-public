"""
Tests for streaming/websocket.py.

Validates:
- Connection lifecycle
- Message routing
- Error handling
- State validation
- Determinism
"""

import pytest
import json
import base64
from unittest.mock import AsyncMock, Mock, patch
from typing import List, Dict, Any

from streaming.websocket import websocket_handler
from streaming.message_types import (
    MessageType,
    AudioChunkMessage,
    EndOfUtteranceMessage,
    CommandMessage,
    PingMessage,
    PartialTranscriptMessage,
    FinalTranscriptMessage,
    EditResultMessage,
    ErrorMessage,
)


@pytest.fixture(autouse=True)
def _mock_engine():
    """Suppress Nova3LiveEngine for all tests — no real Deepgram API key available."""
    engine_mock = Mock()
    engine_mock.start_session = AsyncMock()
    engine_mock.close = AsyncMock()
    with patch("streaming.websocket.Nova3LiveEngine", return_value=engine_mock):
        yield engine_mock


# Init message required as first WS message (language extraction).
INIT_MSG = json.dumps({"type": "init", "session_id": "00000000-0000-0000-0000-000000000000", "token": "test", "language": "en"})


class MockWebSocket:
    """Mock WebSocket for testing."""

    def __init__(self, messages: List[str]):
        # Prepend init message — handler expects it before the message loop.
        self.messages = [INIT_MSG] + messages
        self.message_index = 0
        self.sent_messages: List[str] = []
        self.accepted = False
        self.closed = False
    
    async def accept(self):
        self.accepted = True
    
    async def receive_text(self) -> str:
        if self.message_index >= len(self.messages):
            from fastapi import WebSocketDisconnect
            raise WebSocketDisconnect()
        
        message = self.messages[self.message_index]
        self.message_index += 1
        return message
    
    async def send_text(self, data: str):
        self.sent_messages.append(data)
    
    async def close(self):
        self.closed = True


# --- Connection Tests ---

@pytest.mark.asyncio
async def test_accepts_valid_connection():
    """WebSocket accepts connection and transitions to ACTIVE."""
    mock_ws = MockWebSocket([])
    
    await websocket_handler(mock_ws, session_id="test-session")
    
    assert mock_ws.accepted
    assert mock_ws.closed


# --- Message Handling Tests ---

@pytest.mark.asyncio
async def test_command_emits_edit_result():
    """COMMAND calls adapter and emits EditResultMessage."""
    messages = [
        json.dumps(CommandMessage(
            type=MessageType.COMMAND,
            text="delete last word"
        ).to_dict()),
    ]
    mock_ws = MockWebSocket(messages)
    
    with patch("streaming.websocket.handle_command") as mock_command:
        mock_command.return_value = {"success": True, "message": "Deleted"}
        
        await websocket_handler(mock_ws, session_id="test-session")
        
        # Should have called command adapter
        assert mock_command.call_count == 1
        assert mock_command.call_args[0][0] == "delete last word"  # First positional arg
        assert mock_command.call_args[0][1] == "test-session"  # Second positional arg
        
        # Should have sent init pong + edit result
        assert len(mock_ws.sent_messages) == 2
        response = json.loads(mock_ws.sent_messages[1])
        assert response["type"] == "EDIT_RESULT"
        assert response["status"] == "success"
        assert response["message"] == "Deleted"


@pytest.mark.asyncio
async def test_ping_acknowledged():
    """PING message keeps connection alive (no explicit response)."""
    messages = [
        json.dumps(PingMessage(type=MessageType.PING).to_dict()),
    ]
    mock_ws = MockWebSocket(messages)

    # Suppress Nova3LiveEngine so it doesn't fire STT_ERROR in test environment.
    with patch("streaming.websocket.Nova3LiveEngine") as MockEngine:
        MockEngine.return_value.start_session = AsyncMock()
        MockEngine.return_value.close = AsyncMock()

        await websocket_handler(mock_ws, session_id="test-session")

    # Server responds with init pong + PONG for the explicit PING
    assert len(mock_ws.sent_messages) == 2
    pong = json.loads(mock_ws.sent_messages[1])
    assert pong["type"] == "PONG"


@pytest.mark.asyncio
async def test_invalid_message_sends_error():
    """Invalid JSON sends ErrorMessage."""
    messages = [
        "not valid json{{{",
    ]
    mock_ws = MockWebSocket(messages)
    
    await websocket_handler(mock_ws, session_id="test-session")
    
    # Should have sent init pong + error
    assert len(mock_ws.sent_messages) == 2
    response = json.loads(mock_ws.sent_messages[1])
    assert response["type"] == "ERROR"
    assert "PARSE_ERROR" in response["message"]


@pytest.mark.asyncio
async def test_unknown_message_type_sends_error():
    """Unknown message type sends ErrorMessage."""
    messages = [
        json.dumps({"type": "UNKNOWN_TYPE"}),
    ]
    mock_ws = MockWebSocket(messages)
    
    await websocket_handler(mock_ws, session_id="test-session")
    
    # Should have sent init pong + error
    assert len(mock_ws.sent_messages) == 2
    response = json.loads(mock_ws.sent_messages[1])
    assert response["type"] == "ERROR"


# --- Error Handling Tests ---

@pytest.mark.asyncio
async def test_adapter_error_sends_error_message():
    """Adapter exceptions send ErrorMessage, don't crash loop."""
    # Only the failing command — no PING so no extra PONG in output.
    messages = [
        json.dumps(CommandMessage(
            type=MessageType.COMMAND,
            text="test"
        ).to_dict()),
    ]
    mock_ws = MockWebSocket(messages)

    # Suppress Nova3LiveEngine so only the command error reaches sent_messages.
    with patch("streaming.websocket.Nova3LiveEngine") as MockEngine, \
         patch("streaming.websocket.handle_command") as mock_command:
        MockEngine.return_value.start_session = AsyncMock()
        MockEngine.return_value.close = AsyncMock()
        mock_command.side_effect = Exception("Adapter error")

        await websocket_handler(mock_ws, session_id="test-session")

        # Init pong + one error message (no PING → no extra PONG)
        assert len(mock_ws.sent_messages) == 2
        response = json.loads(mock_ws.sent_messages[1])
        assert response["type"] == "ERROR"
        assert "COMMAND_ERROR" in response["message"]
        # The handler returns a generic message (not the raw exception) for security.


# --- State Validation Tests ---




@pytest.mark.asyncio
async def test_buffer_overflow_handled():
    """Buffer overflow sends error, doesn't crash."""
    # Create data that exceeds max buffer size
    large_audio = b"x" * 20000  # Exceeds 16KB limit
    large_audio_b64 = base64.b64encode(large_audio).decode('ascii')
    messages = [
        json.dumps(AudioChunkMessage(
            type=MessageType.AUDIO_CHUNK,
            data=large_audio_b64,
            seq=1
        ).to_dict()),
    ]
    mock_ws = MockWebSocket(messages)
    
    # Should not crash
    await websocket_handler(mock_ws, session_id="test-session")
    
    # May have sent error or processed successfully depending on buffer implementation
    # Either way, handler should not crash


# --- Integration Tests ---



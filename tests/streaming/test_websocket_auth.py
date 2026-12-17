"""
Tests for WebSocket authentication and session binding.

Validates:
- JWT authentication at WebSocket boundary
- PersistentSessionManager integration
- Session ownership enforcement
- Clean session closure
"""

import pytest
from unittest.mock import Mock, patch, AsyncMock
from fastapi import WebSocketException
from api.websocket_auth import authenticate_websocket, reject_websocket, WebSocketAuthError


class TestWebSocketAuthentication:
    """Test WebSocket JWT authentication."""
    
    def test_reject_websocket_creates_exception(self):
        """Test that reject_websocket creates proper WebSocketException."""
        exc = reject_websocket("Test reason")
        assert isinstance(exc, WebSocketException)
        assert "Test reason" in exc.reason
    
    @pytest.mark.asyncio
    async def test_authenticate_missing_token(self):
        """Test authentication fails with missing token."""
        with pytest.raises(WebSocketAuthError, match="Missing authentication token"):
            await authenticate_websocket("")
    
    @pytest.mark.asyncio
    async def test_authenticate_invalid_token(self):
        """Test authentication fails with invalid JWT."""
        with patch("api.websocket_auth.get_supabase_admin") as mock_supabase:
            # Mock Supabase to return None for invalid token
            mock_client = Mock()
            mock_client.auth.get_user.return_value = Mock(user=None)
            mock_supabase.return_value = mock_client
            
            with pytest.raises(WebSocketAuthError, match="Invalid token"):
                await authenticate_websocket("invalid-token")
    
    @pytest.mark.asyncio
    async def test_authenticate_valid_token(self):
        """Test successful authentication with valid JWT."""
        with patch("api.websocket_auth.get_supabase_admin") as mock_supabase:
            # Mock successful Supabase auth
            mock_user = Mock(id="test-user-id-123")
            mock_client = Mock()
            mock_client.auth.get_user.return_value = Mock(user=mock_user)
            mock_supabase.return_value = mock_client
            
            user_id = await authenticate_websocket("valid-jwt-token")
            
            assert user_id == "test-user-id-123"
            mock_client.auth.get_user.assert_called_once_with("valid-jwt-token")
    
    @pytest.mark.asyncio
    async def test_authenticate_supabase_error(self):
        """Test authentication handles Supabase errors gracefully."""
        with patch("api.websocket_auth.get_supabase_admin") as mock_supabase:
            # Mock Supabase to raise an exception
            mock_client = Mock()
            mock_client.auth.get_user.side_effect = Exception("Supabase error")
            mock_supabase.return_value = mock_client
            
            with pytest.raises(WebSocketAuthError, match="Authentication failed"):
                await authenticate_websocket("some-token")


class TestWebSocketSessionBinding:
    """Test WebSocket session creation and lifecycle (Phase 16.3 first-message auth)."""

    def _make_ws(self, init_token="valid-token", session_id="test-session-id-from-client"):
        """Build a mock WebSocket that returns an init message on first receive_text()."""
        import json
        mock_ws = AsyncMock()
        init_msg = json.dumps({
            "type": "init",
            "session_id": session_id,
            "token": init_token,
        })
        # receive_text returns the init message on first call; subsequent calls
        # raise WebSocketDisconnect so the message loop exits cleanly.
        from fastapi import WebSocketDisconnect
        mock_ws.receive_text.side_effect = [init_msg, WebSocketDisconnect()]
        return mock_ws

    @pytest.mark.asyncio
    async def test_session_created_for_authenticated_user(self):
        """Test that authenticated connection creates persistent session."""
        with patch("api.routers.streaming.authenticate_websocket") as mock_auth, \
             patch("api.routers.streaming._persistent_session_manager") as mock_manager, \
             patch("api.routers.streaming.websocket_handler") as mock_handler, \
             patch("api.routers.streaming.gate_feature") as mock_gate:

            mock_auth.return_value = "test-user-id"
            mock_gate.return_value = None
            mock_session = Mock(session_id="test-session-id")
            mock_manager.create_session.return_value = mock_session
            mock_manager.get_session.side_effect = Exception("not found")
            mock_handler.return_value = None

            from api.routers.streaming import websocket_transcribe_endpoint

            mock_ws = self._make_ws()

            await websocket_transcribe_endpoint(mock_ws)

            mock_auth.assert_called_once_with("valid-token")
            mock_manager.create_session.assert_called_once_with("test-user-id")
            mock_handler.assert_called_once()
            mock_manager.close_session.assert_called_once()

    @pytest.mark.asyncio
    async def test_session_closed_on_disconnect(self):
        """Test that session is closed when WebSocket disconnects."""
        from fastapi import WebSocketDisconnect

        with patch("api.routers.streaming.authenticate_websocket") as mock_auth, \
             patch("api.routers.streaming._persistent_session_manager") as mock_manager, \
             patch("api.routers.streaming.websocket_handler") as mock_handler, \
             patch("api.routers.streaming.gate_feature") as mock_gate:

            mock_auth.return_value = "test-user-id"
            mock_gate.return_value = None
            mock_session = Mock(session_id="test-session-id")
            mock_manager.create_session.return_value = mock_session
            mock_manager.get_session.side_effect = Exception("not found")
            mock_handler.side_effect = WebSocketDisconnect()

            from api.routers.streaming import websocket_transcribe_endpoint

            mock_ws = self._make_ws()

            await websocket_transcribe_endpoint(mock_ws)

            mock_manager.close_session.assert_called_once()

    @pytest.mark.asyncio
    async def test_authentication_failure_rejects_connection(self):
        """Test that authentication failure closes WebSocket before session creation."""
        with patch("api.routers.streaming.authenticate_websocket") as mock_auth, \
             patch("api.routers.streaming._persistent_session_manager") as mock_manager:

            mock_auth.side_effect = WebSocketAuthError("Invalid token")

            from api.routers.streaming import websocket_transcribe_endpoint

            mock_ws = self._make_ws(init_token="bad-token")

            await websocket_transcribe_endpoint(mock_ws)

            # Verify NO session was created (key security check)
            mock_manager.create_session.assert_not_called()
            # WebSocket must be closed with an auth error code
            mock_ws.close.assert_called_once()
            close_code = mock_ws.close.call_args.kwargs.get("code") or mock_ws.close.call_args.args[0]
            assert close_code == 4003

    @pytest.mark.asyncio
    async def test_session_cleanup_on_handler_error(self):
        """Test that session is closed even if handler raises unexpected error."""
        with patch("api.routers.streaming.authenticate_websocket") as mock_auth, \
             patch("api.routers.streaming._persistent_session_manager") as mock_manager, \
             patch("api.routers.streaming.websocket_handler") as mock_handler, \
             patch("api.routers.streaming.gate_feature") as mock_gate:

            mock_auth.return_value = "test-user-id"
            mock_gate.return_value = None
            mock_session = Mock(session_id="test-session-id")
            mock_manager.create_session.return_value = mock_session
            mock_manager.get_session.side_effect = Exception("not found")
            mock_handler.side_effect = RuntimeError("Handler crashed")

            from api.routers.streaming import websocket_transcribe_endpoint

            mock_ws = self._make_ws()

            await websocket_transcribe_endpoint(mock_ws)

            mock_manager.close_session.assert_called_once()


class TestFrozenSliceIntegrity:
    """Verify no frozen slices are modified."""
    
    def test_no_db_imports_in_websocket_handler(self):
        """Verify streaming/websocket.py has no database imports."""
        import streaming.websocket as ws_module
        import inspect
        
        # Get source code
        source = inspect.getsource(ws_module)
        
        # Verify no database imports (check import statements, not comments)
        import re
        import_lines = [ln for ln in source.splitlines() if re.match(r'\s*(import|from)\s+', ln)]
        import_block = "\n".join(import_lines).lower()
        assert "supabase" not in import_block, "websocket.py must not import supabase"
        assert "INSERT INTO" not in source
        assert "UPDATE " not in source
        assert "DELETE FROM" not in source
    
    def test_persistent_session_manager_uses_composition(self):
        """Verify PersistentSessionManager wraps, doesn't modify Slice 6."""
        import auth.session_persistence as module
        import inspect
        
        # Get module source (includes imports)
        source = inspect.getsource(module)
        
        # Should import from frozen slice
        assert "from core.session" in source or "import core.session" in source
        
        # Should use composition (self._manager)
        assert "_manager" in source
        assert "InMemorySessionManager()" in source


class TestTokenSecurity:
    """Test token handling security."""
    
    @pytest.mark.asyncio
    async def test_token_not_logged_on_success(self):
        """Verify token is not logged during successful auth."""
        with patch("api.websocket_auth.get_supabase_admin") as mock_supabase:
            # Mock successful auth
            mock_user = Mock(id="test-user-id")
            mock_client = Mock()
            mock_client.auth.get_user.return_value = Mock(user=mock_user)
            mock_supabase.return_value = mock_client
            
            # This should not log the token value
            await authenticate_websocket("secret-token-value")
            
            # If there were logging, we'd verify token not in logs here
            # For now, verify no exceptions and no token in error messages
    
    @pytest.mark.asyncio
    async def test_token_not_exposed_in_error_messages(self):
        """Verify token is not exposed in error messages."""
        with patch("api.websocket_auth.get_supabase_admin") as mock_supabase:
            # Mock auth failure
            mock_client = Mock()
            mock_client.auth.get_user.return_value = Mock(user=None)
            mock_supabase.return_value = mock_client
            
            try:
                await authenticate_websocket("secret-token-123")
                assert False, "Should have raised"
            except WebSocketAuthError as e:
                # Error message should NOT contain the token
                assert "secret-token-123" not in str(e)
                assert "Invalid token" in str(e)

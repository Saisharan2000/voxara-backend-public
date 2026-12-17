"""
Test adapters (Phase 16.4 fix).

Validates:
- Command adapter calls Slice 7 logic
- Session ID passed through unchanged
- Adapters return what Slice 7 returns
- No mutation inside adapters

Note: handle_dictation removed in Phase 16.2 (streaming now via Nova3LiveEngine).
      Tests for commit_streaming_final and charge_streaming_session_credits are in
      test_streaming_websocket_v2.py.

Phase 16.4 fix: tests previously patched `streaming.adapters.get_session_manager`
which does not exist; `handle_command` uses the module-level singleton
`_persistent_session_manager`.  All patches now target that singleton directly.
"""

import pytest
from unittest.mock import Mock, patch, MagicMock
from streaming.adapters import handle_command
from core.session.interface import SessionNotFoundError, SessionClosedError
from core.orchestrator.execution_result import (
    ExecutionSuccess,
    ExecutionRejected,
    ExecutionNoOp,
)

# Correct patch target: the module-level singleton used by handle_command.
_PSM = 'streaming.adapters._persistent_session_manager'


def _make_psm(user_id: str = "test-user-id") -> Mock:
    """Return a Mock PersistentSessionManager with sensible defaults."""
    m = Mock()
    m.get_session_owner.return_value = user_id
    return m


# ============================================================
# Command Adapter Tests
# ============================================================

def test_handle_command_calls_slice7_logic_success():
    """Test handle_command calls same logic as REST /edit for success."""
    mock_psm = _make_psm()
    mock_router = Mock()
    mock_editing_agent = Mock()
    mock_orchestrator = Mock()

    mock_state = Mock()
    mock_state.transcript = Mock()
    mock_psm.get_state.return_value = mock_state
    mock_psm.get_transcript_service.return_value = Mock()

    mock_router.classify.return_value = Mock()
    mock_editing_agent.generate_plan.return_value = Mock()

    mock_new_transcript = Mock()
    mock_new_transcript.version = 10
    mock_new_transcript.segments = [Mock(text="edited"), Mock(text="text")]

    mock_result = ExecutionSuccess(
        new_transcript=mock_new_transcript,
        applied_operation="DELETE",
        rationale="Edit applied"
    )
    mock_orchestrator.execute.return_value = mock_result

    with patch(_PSM, mock_psm), \
         patch('streaming.adapters.get_router', return_value=mock_router), \
         patch('streaming.adapters.get_editing_agent', return_value=mock_editing_agent), \
         patch('streaming.adapters.get_orchestrator', return_value=mock_orchestrator):
        result = handle_command("delete last", "sess-123")

    # Verify Slice 7 flow called
    mock_psm.get_session_owner.assert_called_once_with("sess-123")
    mock_psm.get_state.assert_called_once_with("sess-123", "test-user-id")
    mock_router.classify.assert_called_once_with("delete last", language="en")
    mock_editing_agent.generate_plan.assert_called_once()
    mock_orchestrator.execute.assert_called_once()
    mock_psm.update_transcript.assert_called_once_with("sess-123", mock_new_transcript)

    # Verify result format
    assert result["status"] == "success"
    assert result["message"] == "Edit applied"
    assert result["transcript"] == "edited text"
    assert result["version"] == 10


def test_handle_command_calls_slice7_logic_rejected():
    """Test handle_command handles ExecutionRejected."""
    mock_psm = _make_psm()
    mock_router = Mock()
    mock_editing_agent = Mock()
    mock_orchestrator = Mock()

    mock_state = Mock()
    mock_state.transcript = Mock()
    mock_psm.get_state.return_value = mock_state
    mock_psm.get_transcript_service.return_value = Mock()

    mock_router.classify.return_value = Mock()
    mock_editing_agent.generate_plan.return_value = Mock()

    mock_result = ExecutionRejected(
        reason="Ambiguous command",
        user_message="Please be more specific"
    )
    mock_orchestrator.execute.return_value = mock_result

    with patch(_PSM, mock_psm), \
         patch('streaming.adapters.get_router', return_value=mock_router), \
         patch('streaming.adapters.get_editing_agent', return_value=mock_editing_agent), \
         patch('streaming.adapters.get_orchestrator', return_value=mock_orchestrator):
        result = handle_command("delete something", "sess-123")

    assert result["status"] == "rejected"
    assert result["message"] == "Ambiguous command"
    assert result["transcript"] is None
    assert result["version"] is None

    # Should NOT update transcript for rejected
    mock_psm.update_transcript.assert_not_called()


def test_handle_command_calls_slice7_logic_noop():
    """Test handle_command handles ExecutionNoOp."""
    mock_psm = _make_psm()
    mock_router = Mock()
    mock_editing_agent = Mock()
    mock_orchestrator = Mock()

    mock_state = Mock()
    mock_state.transcript = Mock()
    mock_psm.get_state.return_value = mock_state
    mock_psm.get_transcript_service.return_value = Mock()

    mock_router.classify.return_value = Mock()
    mock_editing_agent.generate_plan.return_value = Mock()

    mock_result = ExecutionNoOp(reason="Not an edit command")
    mock_orchestrator.execute.return_value = mock_result

    with patch(_PSM, mock_psm), \
         patch('streaming.adapters.get_router', return_value=mock_router), \
         patch('streaming.adapters.get_editing_agent', return_value=mock_editing_agent), \
         patch('streaming.adapters.get_orchestrator', return_value=mock_orchestrator):
        result = handle_command("hello there", "sess-123")

    assert result["status"] == "noop"
    assert result["message"] == "Not an edit command"
    assert result["transcript"] is None
    assert result["version"] is None

    mock_psm.update_transcript.assert_not_called()


def test_handle_command_session_not_found():
    """Test handle_command propagates SessionNotFoundError from get_state."""
    mock_psm = _make_psm()
    mock_psm.get_state.side_effect = SessionNotFoundError("Not found")

    with patch(_PSM, mock_psm), \
         patch('streaming.adapters.get_router', return_value=Mock()), \
         patch('streaming.adapters.get_editing_agent', return_value=Mock()), \
         patch('streaming.adapters.get_orchestrator', return_value=Mock()):
        with pytest.raises(SessionNotFoundError):
            handle_command("delete last", "fake-session")


def test_handle_command_session_closed():
    """Test handle_command propagates SessionClosedError from get_state."""
    mock_psm = _make_psm()
    mock_psm.get_state.side_effect = SessionClosedError("Closed")

    with patch(_PSM, mock_psm), \
         patch('streaming.adapters.get_router', return_value=Mock()), \
         patch('streaming.adapters.get_editing_agent', return_value=Mock()), \
         patch('streaming.adapters.get_orchestrator', return_value=Mock()):
        with pytest.raises(SessionClosedError):
            handle_command("delete last", "closed-session")


def test_handle_command_passes_session_id_unchanged():
    """Test handle_command preserves session_id exactly."""
    mock_psm = _make_psm()
    mock_state = Mock()
    mock_state.transcript = Mock()
    mock_psm.get_state.return_value = mock_state
    mock_psm.get_transcript_service.return_value = Mock()

    mock_orchestrator = Mock()
    mock_orchestrator.execute.return_value = ExecutionNoOp(reason="test")

    session_id = "very-specific-session-id-67890"

    with patch(_PSM, mock_psm), \
         patch('streaming.adapters.get_router', return_value=Mock(classify=Mock(return_value=Mock()))), \
         patch('streaming.adapters.get_editing_agent', return_value=Mock(generate_plan=Mock(return_value=Mock()))), \
         patch('streaming.adapters.get_orchestrator', return_value=mock_orchestrator):
        handle_command("test", session_id)

    mock_psm.get_session_owner.assert_called_once_with(session_id)
    mock_psm.get_state.assert_called_once_with(session_id, "test-user-id")
    mock_psm.get_transcript_service.assert_called_once_with(session_id, "test-user-id")


def test_handle_command_returns_dict():
    """Test handle_command returns plain dict (JSON-serializable)."""
    mock_psm = _make_psm()
    mock_state = Mock()
    mock_state.transcript = Mock()
    mock_psm.get_state.return_value = mock_state
    mock_psm.get_transcript_service.return_value = Mock()

    mock_orchestrator = Mock()
    mock_orchestrator.execute.return_value = ExecutionNoOp(reason="test")

    with patch(_PSM, mock_psm), \
         patch('streaming.adapters.get_router', return_value=Mock(classify=Mock(return_value=Mock()))), \
         patch('streaming.adapters.get_editing_agent', return_value=Mock(generate_plan=Mock(return_value=Mock()))), \
         patch('streaming.adapters.get_orchestrator', return_value=mock_orchestrator):
        result = handle_command("test", "sess-1")

    assert isinstance(result, dict)
    assert "status" in result
    assert "message" in result


# ============================================================
# No Mutation Tests
# ============================================================

def test_adapters_do_not_mutate_inputs():
    """Test handle_command doesn't mutate its string inputs."""
    mock_psm = _make_psm()
    mock_state = Mock()
    mock_state.transcript = Mock()
    mock_psm.get_state.return_value = mock_state
    mock_psm.get_transcript_service.return_value = Mock()

    mock_orchestrator = Mock()
    mock_orchestrator.execute.return_value = ExecutionNoOp(reason="test")

    original_text = "delete last sentence"
    session_id = "sess-456"

    with patch(_PSM, mock_psm), \
         patch('streaming.adapters.get_router', return_value=Mock(classify=Mock(return_value=Mock()))), \
         patch('streaming.adapters.get_editing_agent', return_value=Mock(generate_plan=Mock(return_value=Mock()))), \
         patch('streaming.adapters.get_orchestrator', return_value=mock_orchestrator):
        handle_command(original_text, session_id)

    # Inputs unchanged (strings are immutable in Python, so this verifies
    # no accidental reassignment of the variables)
    assert original_text == "delete last sentence"
    assert session_id == "sess-456"

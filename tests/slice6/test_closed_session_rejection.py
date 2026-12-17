"""Tests for closed session rejection.

Validates closed session immutability.
"""

import pytest
from datetime import datetime

from core.session.manager import InMemorySessionManager
from core.session.interface import (
    SessionClosedError,
    SessionAlreadyClosedError,
    SessionNotFoundError,
)
from core.transcript.models import Transcript, TranscriptSegment


class TestClosedSessionRejection:
    """Test closed session behavior."""
    
    def test_update_transcript_on_closed_raises_error(self):
        """update_transcript() on closed session should raise error."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Close session
        manager.close_session(state.session_id)
        
        # Try to update
        transcript = Transcript(
            transcript_id="transcript-1",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-1", text="Test", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        
        with pytest.raises(SessionClosedError) as exc_info:
            manager.update_transcript(state.session_id, transcript)
        
        assert "closed" in str(exc_info.value).lower()
        assert state.session_id in str(exc_info.value)
    
    def test_get_transcript_service_on_closed_raises_error(self):
        """get_transcript_service() on closed session should raise error."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Close session
        manager.close_session(state.session_id)
        
        # Try to get service
        with pytest.raises(SessionClosedError) as exc_info:
            manager.get_transcript_service(state.session_id)
        
        assert "closed" in str(exc_info.value).lower()
        assert state.session_id in str(exc_info.value)
    
    def test_get_state_on_closed_returns_inactive_state(self):
        """get_state() on closed session should return is_active=False."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Give session a transcript
        transcript = Transcript(
            transcript_id="transcript-2",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-1", text="Test", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript)
        
        # Close session
        manager.close_session(state.session_id)
        
        # get_state() should succeed
        state_closed = manager.get_state(state.session_id)
        
        assert state_closed.is_active is False
        assert state_closed.transcript is not None  # Preserved
        assert state_closed.transcript.version == 0
    
    def test_cannot_reopen_closed_session(self):
        """Closed sessions cannot be reopened."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Close session
        manager.close_session(state.session_id)
        
        # No reopen method exists
        assert not hasattr(manager, 'reopen_session')
        assert not hasattr(manager, 'activate_session')
        
        # Closed is permanent
        state_check = manager.get_state(state.session_id)
        assert state_check.is_active is False
    
    def test_closing_already_closed_raises_error(self):
        """Closing already closed session should raise error."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Close once
        manager.close_session(state.session_id)
        
        # Close again
        with pytest.raises(SessionAlreadyClosedError) as exc_info:
            manager.close_session(state.session_id)
        
        assert "already closed" in str(exc_info.value).lower()
        assert state.session_id in str(exc_info.value)
    
    def test_closing_nonexistent_raises_error(self):
        """Closing non-existent session should raise error."""
        manager = InMemorySessionManager()
        
        fake_id = "fake-session-id"
        
        with pytest.raises(SessionNotFoundError) as exc_info:
            manager.close_session(fake_id)
        
        assert "not found" in str(exc_info.value).lower()
        assert fake_id in str(exc_info.value)
    
    def test_transcript_preserved_after_close(self):
        """Transcript should be preserved after close."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Give session a transcript v5
        transcript_v5 = Transcript(
            transcript_id="transcript-3",
            version=5,
            segments=[
                TranscriptSegment(segment_id="seg-1", text="Preserved", start_time=0.0, end_time=1.0),
                TranscriptSegment(segment_id="seg-2", text="Content", start_time=1.0, end_time=2.0),
            ],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_v5)
        
        # Close session
        manager.close_session(state.session_id)
        
        # Transcript should be preserved
        state_closed = manager.get_state(state.session_id)
        
        assert state_closed.transcript is not None
        assert state_closed.transcript.version == 5
        assert len(state_closed.transcript.segments) == 2
        assert state_closed.transcript.segments[0].text == "Preserved"
        assert state_closed.transcript.segments[1].text == "Content"

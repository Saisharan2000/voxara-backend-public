"""Tests for lifecycle transitions.

Validates session lifecycle correctness.
"""

import pytest
from datetime import datetime

from core.session.manager import InMemorySessionManager
from core.session.interface import SessionClosedError
from core.transcript.models import Transcript, TranscriptSegment


class TestLifecycleTransitions:
    """Test session lifecycle behavior."""
    
    def test_create_active_close_normal_flow(self):
        """Normal lifecycle: create → active → close."""
        manager = InMemorySessionManager()
        
        # Create
        state = manager.create_session()
        assert state.is_active is True
        
        # Perform operations
        transcript = Transcript(
            transcript_id="transcript-1",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-1", text="Test", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript)
        
        state_active = manager.get_state(state.session_id)
        assert state_active.is_active is True
        
        # Close
        manager.close_session(state.session_id)
        
        state_closed = manager.get_state(state.session_id)
        assert state_closed.is_active is False
    
    def test_cannot_transition_back_from_closed(self):
        """Cannot transition back from closed state."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Close
        manager.close_session(state.session_id)
        
        # No method to reopen
        assert not hasattr(manager, 'reopen_session')
        assert not hasattr(manager, 'activate_session')
        assert not hasattr(manager, 'open_session')
        
        # Closed is terminal
        state_check = manager.get_state(state.session_id)
        assert state_check.is_active is False
    
    def test_active_session_allows_all_operations(self):
        """Active session should allow all operations."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # All operations should succeed
        
        # get_state()
        state_check = manager.get_state(state.session_id)
        assert state_check.is_active is True
        
        # get_transcript_service()
        service = manager.get_transcript_service(state.session_id)
        assert service is not None
        
        # update_transcript()
        transcript = Transcript(
            transcript_id="transcript-2",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-1", text="Test", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript)
        
        state_final = manager.get_state(state.session_id)
        assert state_final.transcript is not None
    
    def test_closed_session_rejects_mutations(self):
        """Closed session should reject all mutations."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Close session
        manager.close_session(state.session_id)
        
        # get_transcript_service() → rejected
        with pytest.raises(SessionClosedError):
            manager.get_transcript_service(state.session_id)
        
        # update_transcript() → rejected
        transcript = Transcript(
            transcript_id="transcript-3",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-1", text="Test", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        with pytest.raises(SessionClosedError):
            manager.update_transcript(state.session_id, transcript)
    
    def test_closed_session_allows_reads(self):
        """Closed session should allow read operations."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Give it a transcript
        transcript = Transcript(
            transcript_id="transcript-4",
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
        assert state_closed.transcript is not None
        assert state_closed.transcript.version == 0
    
    def test_lifecycle_is_deterministic(self):
        """Lifecycle should be deterministic."""
        manager = InMemorySessionManager()
        
        # Create 10 sessions
        sessions = []
        for i in range(10):
            state = manager.create_session()
            
            # Each follows same lifecycle
            assert state.is_active is True
            assert state.transcript is None
            
            # Add transcript
            transcript = Transcript(
                transcript_id=f"transcript-{i}",
                version=0,
                segments=[TranscriptSegment(segment_id=f"seg-{i}", text=f"Session {i}", start_time=0.0, end_time=1.0)],
                created_at=datetime.now(),
                updated_at=datetime.now()
            )
            manager.update_transcript(state.session_id, transcript)
            
            # Close
            manager.close_session(state.session_id)
            
            # Verify closed
            state_closed = manager.get_state(state.session_id)
            assert state_closed.is_active is False
            
            sessions.append(state_closed)
        
        # All should be closed with transcripts
        for session_state in sessions:
            assert session_state.is_active is False
            assert session_state.transcript is not None
            assert session_state.transcript.version == 0

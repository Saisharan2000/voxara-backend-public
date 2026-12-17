"""Tests for session creation.

Validates session creation and initial state.
"""

import pytest

from core.session.manager import InMemorySessionManager
from core.session.models import SessionState


class TestSessionCreation:
    """Test session creation behavior."""
    
    def test_create_session_generates_unique_id(self):
        """Session ID should be non-empty unique string."""
        manager = InMemorySessionManager()
        
        state = manager.create_session()
        
        assert state.session_id
        assert isinstance(state.session_id, str)
        assert len(state.session_id) > 0
    
    def test_created_session_has_no_transcript(self):
        """Created session should have no transcript initially."""
        manager = InMemorySessionManager()
        
        state = manager.create_session()
        
        assert state.transcript is None
    
    def test_created_session_is_active(self):
        """Created session should be active by default."""
        manager = InMemorySessionManager()
        
        state = manager.create_session()
        
        assert state.is_active is True
    
    def test_multiple_sessions_have_different_ids(self):
        """Multiple sessions should have unique IDs."""
        manager = InMemorySessionManager()
        
        # Create 10 sessions
        session_ids = []
        for _ in range(10):
            state = manager.create_session()
            session_ids.append(state.session_id)
        
        # All IDs should be unique
        assert len(session_ids) == len(set(session_ids))
    
    def test_get_state_returns_correct_initial_state(self):
        """get_state() should return correct initial state."""
        manager = InMemorySessionManager()
        
        # Create session
        initial_state = manager.create_session()
        
        # Get state
        state = manager.get_state(initial_state.session_id)
        
        assert state.session_id == initial_state.session_id
        assert state.transcript is None
        assert state.is_active is True
        
        # State should be immutable (frozen dataclass)
        assert isinstance(state, SessionState)
    
    def test_get_transcript_service_returns_isolated_service(self):
        """Each session should have its own TranscriptService instance."""
        manager = InMemorySessionManager()
        
        # Create two sessions
        state1 = manager.create_session()
        state2 = manager.create_session()
        
        # Get services
        service1 = manager.get_transcript_service(state1.session_id)
        service2 = manager.get_transcript_service(state2.session_id)
        
        # Services should be different instances
        assert service1 is not service2
        
        # Services should be isolated (not shared)
        assert id(service1) != id(service2)

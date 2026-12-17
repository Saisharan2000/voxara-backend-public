"""Tests for session isolation.

Validates cross-session isolation guarantees.
"""

import pytest
from datetime import datetime

from core.session.manager import InMemorySessionManager
from core.transcript.models import Transcript, TranscriptSegment


class TestIsolation:
    """Test session isolation behavior."""
    
    def test_session_a_cannot_see_session_b_transcript(self):
        """Session A should not see Session B's transcript."""
        manager = InMemorySessionManager()
        
        # Create two sessions
        state_a = manager.create_session()
        state_b = manager.create_session()
        
        # Give Session A a transcript
        transcript_a = Transcript(
            transcript_id="transcript-1",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-a", text="Session A text", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state_a.session_id, transcript_a)
        
        # Give Session B a different transcript
        transcript_b = Transcript(
            transcript_id="transcript-2",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-b", text="Session B text", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state_b.session_id, transcript_b)
        
        # Each session should only see its own transcript
        state_a_updated = manager.get_state(state_a.session_id)
        state_b_updated = manager.get_state(state_b.session_id)
        
        assert state_a_updated.transcript.segments[0].text == "Session A text"
        assert state_b_updated.transcript.segments[0].text == "Session B text"
    
    def test_session_a_service_cannot_modify_session_b(self):
        """Session A's service should not affect Session B."""
        manager = InMemorySessionManager()
        
        # Create two sessions
        state_a = manager.create_session()
        state_b = manager.create_session()
        
        # Give both sessions transcripts
        transcript_a = Transcript(
            transcript_id="transcript-3",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-a", text="A", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        transcript_b = Transcript(
            transcript_id="transcript-4",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-b", text="B", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state_a.session_id, transcript_a)
        manager.update_transcript(state_b.session_id, transcript_b)
        
        # Get services
        service_a = manager.get_transcript_service(state_a.session_id)
        service_b = manager.get_transcript_service(state_b.session_id)
        
        # Services should be different instances
        assert service_a is not service_b
        
        # Session B should still have its original transcript
        state_b_check = manager.get_state(state_b.session_id)
        assert state_b_check.transcript.segments[0].text == "B"
    
    def test_updating_session_a_doesnt_affect_session_b(self):
        """Updating Session A should not affect Session B."""
        manager = InMemorySessionManager()
        
        # Create two sessions
        state_a = manager.create_session()
        state_b = manager.create_session()
        
        # Give both same initial transcript
        transcript_v1 = Transcript(
            transcript_id="transcript-5",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-1", text="Initial", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state_a.session_id, transcript_v1)
        manager.update_transcript(state_b.session_id, transcript_v1)
        
        # Update Session A
        transcript_v2 = Transcript(
            transcript_id="transcript-6",
            version=1,
            segments=[TranscriptSegment(segment_id="seg-2", text="Updated", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state_a.session_id, transcript_v2)
        
        # Session A should have v2, Session B still v1
        state_a_updated = manager.get_state(state_a.session_id)
        state_b_updated = manager.get_state(state_b.session_id)
        
        assert state_a_updated.transcript.version == 1
        assert state_b_updated.transcript.version == 0
    
    def test_closing_session_a_doesnt_affect_session_b(self):
        """Closing Session A should not affect Session B."""
        manager = InMemorySessionManager()
        
        # Create two sessions
        state_a = manager.create_session()
        state_b = manager.create_session()
        
        # Close Session A
        manager.close_session(state_a.session_id)
        
        # Session A should be closed, Session B still active
        state_a_closed = manager.get_state(state_a.session_id)
        state_b_active = manager.get_state(state_b.session_id)
        
        assert state_a_closed.is_active is False
        assert state_b_active.is_active is True
    
    def test_concurrent_operations_on_different_sessions_allowed(self):
        """Operations on different sessions should not block each other."""
        manager = InMemorySessionManager()
        
        # Create two sessions
        state_a = manager.create_session()
        state_b = manager.create_session()
        
        # Update both sessions (should not block)
        transcript_a = Transcript(
            transcript_id="transcript-7",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-a", text="A", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        transcript_b = Transcript(
            transcript_id="transcript-8",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-b", text="B", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        
        manager.update_transcript(state_a.session_id, transcript_a)
        manager.update_transcript(state_b.session_id, transcript_b)
        
        # Both should succeed
        state_a_check = manager.get_state(state_a.session_id)
        state_b_check = manager.get_state(state_b.session_id)
        
        assert state_a_check.transcript is not None
        assert state_b_check.transcript is not None
    
    def test_each_session_has_unique_transcript_service_instance(self):
        """Each session should have unique TranscriptService instance."""
        manager = InMemorySessionManager()
        
        # Create two sessions
        state_a = manager.create_session()
        state_b = manager.create_session()
        
        # Get services
        service_a = manager.get_transcript_service(state_a.session_id)
        service_b = manager.get_transcript_service(state_b.session_id)
        
        # Should be different instances
        assert service_a is not service_b
        assert id(service_a) != id(service_b)
    
    def test_service_instances_are_not_shared(self):
        """Service instances should never be shared across sessions."""
        manager = InMemorySessionManager()
        
        # Create 5 sessions
        sessions = [manager.create_session() for _ in range(5)]
        
        # Get all services
        services = [
            manager.get_transcript_service(session.session_id)
            for session in sessions
        ]
        
        # All should be different instances
        service_ids = [id(service) for service in services]
        assert len(service_ids) == len(set(service_ids))
    
    def test_transcript_versions_are_independent(self):
        """Transcript versions should be independent across sessions."""
        manager = InMemorySessionManager()
        
        # Create two sessions
        state_a = manager.create_session()
        state_b = manager.create_session()
        
        # Session A: v0
        transcript_a_v0 = Transcript(
            transcript_id="transcript-9",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-a", text="A v0", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state_a.session_id, transcript_a_v0)
        
        # Session B: v0
        transcript_b_v0 = Transcript(
            transcript_id="transcript-10",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-b", text="B v0", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state_b.session_id, transcript_b_v0)
        
        # Session A: v1
        transcript_a_v1 = Transcript(
            transcript_id="transcript-11",
            version=1,
            segments=[TranscriptSegment(segment_id="seg-a", text="A v1", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state_a.session_id, transcript_a_v1)
        
        # Session A should be v1, Session B still v0
        state_a_check = manager.get_state(state_a.session_id)
        state_b_check = manager.get_state(state_b.session_id)
        
        assert state_a_check.transcript.version == 1
        assert state_b_check.transcript.version == 0
        
        # Session B: v1 (independent of A)
        transcript_b_v1 = Transcript(
            transcript_id="transcript-12",
            version=1,
            segments=[TranscriptSegment(segment_id="seg-b", text="B v1", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state_b.session_id, transcript_b_v1)
        
        # Both should be v1 independently
        state_a_final = manager.get_state(state_a.session_id)
        state_b_final = manager.get_state(state_b.session_id)
        
        assert state_a_final.transcript.version == 1
        assert state_b_final.transcript.version == 1

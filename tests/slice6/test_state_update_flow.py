"""Tests for state update flow.

Validates transcript update flow and version management.
"""

import pytest
from datetime import datetime

from core.session.manager import InMemorySessionManager
from core.session.interface import InvalidVersionError
from core.session.models import SessionState
from core.transcript.models import Transcript, TranscriptSegment


class TestStateUpdateFlow:
    """Test state update flow."""
    
    def test_orchestrator_success_updates_transcript(self):
        """Orchestrator success should update transcript."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Initial transcript v1
        transcript_v1 = Transcript(
            transcript_id="transcript-1",
            version=1,
            segments=[TranscriptSegment(segment_id="seg-1", text="Version 1", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_v1)
        
        # Simulate orchestrator success with v2
        transcript_v2 = Transcript(
            transcript_id="transcript-2",
            version=2,
            segments=[TranscriptSegment(segment_id="seg-2", text="Version 2", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_v2)
        
        # State should reflect v2
        state_updated = manager.get_state(state.session_id)
        assert state_updated.transcript.version == 2
    
    def test_transcript_version_increments_correctly(self):
        """Transcript version should increment monotonically."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # v0 → v1 → v2 → v3
        for version in range(4):
            transcript = Transcript(
                transcript_id=f"transcript-{version}",
                version=version,
                segments=[TranscriptSegment(segment_id=f"seg-{version}", text=f"v{version}", start_time=0.0, end_time=1.0)],
                created_at=datetime.now(),
                updated_at=datetime.now()
            )
            manager.update_transcript(state.session_id, transcript)
            
            state_check = manager.get_state(state.session_id)
            assert state_check.transcript.version == version
    
    def test_get_state_reflects_new_transcript(self):
        """get_state() should reflect new transcript immediately."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Update transcript
        transcript_new = Transcript(
            transcript_id="transcript-10",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-1", text="New content", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_new)
        
        # get_state() immediately
        state_updated = manager.get_state(state.session_id)
        
        assert state_updated.transcript is not None
        assert state_updated.transcript.version == 0
        assert state_updated.transcript.segments[0].text == "New content"
    
    def test_original_transcript_never_modified(self):
        """Original transcript should never be modified (immutability)."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Create transcript t1
        transcript_t1 = Transcript(
            transcript_id="transcript-11",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-1", text="Original", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_t1)
        
        # Get old transcript
        old_state = manager.get_state(state.session_id)
        old_transcript = old_state.transcript
        old_text = old_transcript.segments[0].text
        
        # Update to t2
        transcript_t2 = Transcript(
            transcript_id="transcript-12",
            version=1,
            segments=[TranscriptSegment(segment_id="seg-2", text="Updated", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_t2)
        
        # Old transcript should be unchanged
        assert old_transcript.segments[0].text == old_text
        assert old_transcript.segments[0].text == "Original"
        assert old_transcript is not transcript_t2
    
    def test_update_with_lower_version_rejected(self):
        """Update with lower version should be rejected."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Start with v5
        transcript_v5 = Transcript(
            transcript_id="transcript-13",
            version=5,
            segments=[TranscriptSegment(segment_id="seg-1", text="v5", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_v5)
        
        # Try to update with v3
        transcript_v3 = Transcript(
            transcript_id="transcript-14",
            version=3,
            segments=[TranscriptSegment(segment_id="seg-2", text="v3", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        
        with pytest.raises(InvalidVersionError) as exc_info:
            manager.update_transcript(state.session_id, transcript_v3)
        
        assert "version must increase" in str(exc_info.value).lower()
        assert "5" in str(exc_info.value)  # Current version
        assert "3" in str(exc_info.value)  # New version
    
    def test_update_with_same_version_rejected(self):
        """Update with same version should be rejected."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Start with v5
        transcript_v5 = Transcript(
            transcript_id="transcript-15",
            version=5,
            segments=[TranscriptSegment(segment_id="seg-1", text="v5 first", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_v5)
        
        # Try to update with v5 again
        transcript_v5_again = Transcript(
            transcript_id="transcript-16",
            version=5,
            segments=[TranscriptSegment(segment_id="seg-2", text="v5 second", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        
        with pytest.raises(InvalidVersionError) as exc_info:
            manager.update_transcript(state.session_id, transcript_v5_again)
        
        assert "version must increase" in str(exc_info.value).lower()
    
    def test_update_enforces_monotonic_version(self):
        """Update should enforce monotonic version increases."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Start with v2
        transcript_v2 = Transcript(
            transcript_id="transcript-17",
            version=2,
            segments=[TranscriptSegment(segment_id="seg-1", text="v2", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_v2)
        
        # v1 → rejected
        transcript_v1 = Transcript(
            transcript_id="transcript-18",
            version=1,
            segments=[TranscriptSegment(segment_id="seg-2", text="v1", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        with pytest.raises(InvalidVersionError):
            manager.update_transcript(state.session_id, transcript_v1)
        
        # v2 → rejected
        transcript_v2_again = Transcript(
            transcript_id="transcript-19",
            version=2,
            segments=[TranscriptSegment(segment_id="seg-3", text="v2 again", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        with pytest.raises(InvalidVersionError):
            manager.update_transcript(state.session_id, transcript_v2_again)
        
        # v3 → succeeds
        transcript_v3 = Transcript(
            transcript_id="transcript-20",
            version=3,
            segments=[TranscriptSegment(segment_id="seg-4", text="v3", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_v3)
        
        state_final = manager.get_state(state.session_id)
        assert state_final.transcript.version == 3
    
    def test_snapshot_returned_is_immutable(self):
        """Snapshot returned by get_state() should be immutable."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Create transcript
        transcript = Transcript(
            transcript_id="transcript-21",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-1", text="Test", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript)
        
        # Get state
        state_snapshot = manager.get_state(state.session_id)
        
        # Should be frozen dataclass
        assert isinstance(state_snapshot, SessionState)
        
        # Cannot modify (frozen)
        with pytest.raises(Exception):  # FrozenInstanceError or AttributeError
            state_snapshot.is_active = False
        
        with pytest.raises(Exception):
            state_snapshot.transcript = None

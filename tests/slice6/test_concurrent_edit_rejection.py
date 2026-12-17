"""Tests for concurrent edit rejection.

Validates single-writer-per-session policy.
"""

import pytest
from threading import Thread
import time
from datetime import datetime

from core.session.manager import InMemorySessionManager
from core.session.interface import ConcurrentOperationError
from core.transcript.models import Transcript, TranscriptSegment


class TestConcurrentEditRejection:
    """Test concurrent operation rejection."""
    
    def test_second_edit_during_first_edit_rejected(self):
        """Second edit during first edit should be rejected."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Create initial transcript
        transcript_v0 = Transcript(
            transcript_id="transcript-1a",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-1", text="Initial", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_v0)
        
        # Get the record and acquire lock manually to simulate in-progress operation
        record = manager._get_record(state.session_id)
        record.lock.acquire()
        record._operation_in_progress = True
        
        try:
            # Try to update while operation in progress
            transcript_v1 = Transcript(
                transcript_id="transcript-2",
                version=1,
                segments=[TranscriptSegment(segment_id="seg-2", text="Concurrent", start_time=0.0, end_time=1.0)],
                created_at=datetime.now(),
                updated_at=datetime.now()
            )
            
            with pytest.raises(ConcurrentOperationError) as exc_info:
                manager.update_transcript(state.session_id, transcript_v1)
            
            assert "concurrent" in str(exc_info.value).lower()
            assert state.session_id in str(exc_info.value)
        finally:
            # Clean up
            record._operation_in_progress = False
            record.lock.release()
        
        # After lock released, update should succeed
        transcript_v1 = Transcript(
            transcript_id="transcript-3",
            version=1,
            segments=[TranscriptSegment(segment_id="seg-2", text="After lock", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_v1)
        
        state_updated = manager.get_state(state.session_id)
        assert state_updated.transcript.version == 1
    
    def test_reads_during_write_allowed(self):
        """Reads should be allowed during write operations."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Create initial transcript
        transcript_v0 = Transcript(
            transcript_id="transcript-4a",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-1", text="Initial", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_v0)
        
        # Get the record and acquire lock to simulate write in progress
        record = manager._get_record(state.session_id)
        record.lock.acquire()
        
        try:
            # Read should succeed during write
            state_during_write = manager.get_state(state.session_id)
            assert state_during_write.transcript.version == 0
            
            # Multiple reads should succeed
            for _ in range(5):
                state_read = manager.get_state(state.session_id)
                assert state_read.session_id == state.session_id
        finally:
            record.lock.release()
    
    def test_write_after_write_completes_allowed(self):
        """Write after write completes should be allowed."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # First write
        transcript_v0 = Transcript(
            transcript_id="transcript-5",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-1", text="First", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_v0)
        
        # Second write (after first completes)
        transcript_v1 = Transcript(
            transcript_id="transcript-6",
            version=1,
            segments=[TranscriptSegment(segment_id="seg-2", text="Second", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_v1)
        
        # Both writes should succeed
        state_final = manager.get_state(state.session_id)
        assert state_final.transcript.version == 1
    
    def test_rejection_includes_clear_error_message(self):
        """Rejection should include clear error message."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Create initial transcript
        transcript_v0 = Transcript(
            transcript_id="transcript-7a",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-1", text="Initial", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_v0)
        
        # Simulate operation in progress
        record = manager._get_record(state.session_id)
        record.lock.acquire()
        record._operation_in_progress = True
        
        try:
            transcript_v1 = Transcript(
                transcript_id="transcript-8",
                version=1,
                segments=[TranscriptSegment(segment_id="seg-2", text="Concurrent", start_time=0.0, end_time=1.0)],
                created_at=datetime.now(),
                updated_at=datetime.now()
            )
            
            with pytest.raises(ConcurrentOperationError) as exc_info:
                manager.update_transcript(state.session_id, transcript_v1)
            
            error_message = str(exc_info.value)
            assert "concurrent" in error_message.lower() or "operation" in error_message.lower()
            assert state.session_id in error_message
        finally:
            record._operation_in_progress = False
            record.lock.release()
    
    def test_failed_operation_doesnt_corrupt_state(self):
        """Failed operation should not corrupt state."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Create initial transcript v1
        transcript_v1 = Transcript(
            transcript_id="transcript-9",
            version=1,
            segments=[TranscriptSegment(segment_id="seg-1", text="Version 1", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_v1)
        
        # Simulate operation in progress
        record = manager._get_record(state.session_id)
        record.lock.acquire()
        record._operation_in_progress = True
        
        try:
            # Try to update (should fail)
            transcript_v2 = Transcript(
                transcript_id="transcript-10",
                version=2,
                segments=[TranscriptSegment(segment_id="seg-2", text="Version 2", start_time=0.0, end_time=1.0)],
                created_at=datetime.now(),
                updated_at=datetime.now()
            )
            
            with pytest.raises(ConcurrentOperationError):
                manager.update_transcript(state.session_id, transcript_v2)
        finally:
            record._operation_in_progress = False
            record.lock.release()
        
        # State should still be v1 (not corrupted)
        state_check = manager.get_state(state.session_id)
        assert state_check.transcript.version == 1
        assert state_check.transcript.segments[0].text == "Version 1"
    
    def test_successful_operation_after_rejection_works(self):
        """Successful operation after rejection should work."""
        manager = InMemorySessionManager()
        state = manager.create_session()
        
        # Create initial transcript
        transcript_v0 = Transcript(
            transcript_id="transcript-11a",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-1", text="Initial", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_v0)
        
        # Simulate operation in progress
        record = manager._get_record(state.session_id)
        record.lock.acquire()
        record._operation_in_progress = True
        
        try:
            # Try to update (should fail)
            transcript_v1_fail = Transcript(
                transcript_id="transcript-12",
                version=1,
                segments=[TranscriptSegment(segment_id="seg-2", text="Failed", start_time=0.0, end_time=1.0)],
                created_at=datetime.now(),
                updated_at=datetime.now()
            )
            
            with pytest.raises(ConcurrentOperationError):
                manager.update_transcript(state.session_id, transcript_v1_fail)
        finally:
            record._operation_in_progress = False
            record.lock.release()
        
        # Now update should succeed
        transcript_v1_success = Transcript(
            transcript_id="transcript-13",
            version=1,
            segments=[TranscriptSegment(segment_id="seg-3", text="Success", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        manager.update_transcript(state.session_id, transcript_v1_success)
        
        state_final = manager.get_state(state.session_id)
        assert state_final.transcript.version == 1
        assert state_final.transcript.segments[0].text == "Success"

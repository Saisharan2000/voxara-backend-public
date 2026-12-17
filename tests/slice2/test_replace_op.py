"""
Tests for REPLACE edit operation.

Validates ReplaceOp implementation.
"""
import pytest
from backend_v2.core.transcript.service import InMemoryTranscriptService
from backend_v2.core.transcript.edit_ops import ReplaceOp


class TestReplaceOp:
    """REPLACE operation test suite."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.service = InMemoryTranscriptService()
    
    def test_replace_segment_text(self):
        """Test replacing text in a segment."""
        transcript = self.service.create_from_text("Original text")
        seg_id = transcript.segments[0].segment_id
        
        edit = ReplaceOp(
            operation="REPLACE",
            segment_id=seg_id,
            text="Replaced text"
        )
        
        new_transcript = self.service.apply_edit(transcript, edit)
        
        assert new_transcript.version == 2
        assert len(new_transcript.segments) == 1
        assert new_transcript.segments[0].text == "Replaced text"
        assert new_transcript.segments[0].segment_id == seg_id
    
    def test_replace_preserves_timing(self):
        """Test that replace preserves segment timing."""
        transcript = self.service.create_from_text("Test")
        original_segment = transcript.segments[0]
        
        edit = ReplaceOp(
            operation="REPLACE",
            segment_id=original_segment.segment_id,
            text="Modified"
        )
        
        new_transcript = self.service.apply_edit(transcript, edit)
        new_segment = new_transcript.segments[0]
        
        # Critical: start_time and end_time must not change
        assert new_segment.start_time == original_segment.start_time
        assert new_segment.end_time == original_segment.end_time
        assert new_segment.segment_id == original_segment.segment_id
    
    def test_replace_invalid_segment_id(self):
        """Test replace with non-existent segment ID."""
        transcript = self.service.create_from_text("Test")
        
        edit = ReplaceOp(
            operation="REPLACE",
            segment_id="invalid-id",
            text="New text"
        )
        
        with pytest.raises(ValueError, match="Target segment not found"):
            self.service.apply_edit(transcript, edit)
    
    def test_replace_creates_new_segment(self):
        """Test that replace creates new segment (immutability)."""
        transcript = self.service.create_from_text("Original")
        original_segment = transcript.segments[0]
        
        edit = ReplaceOp(
            operation="REPLACE",
            segment_id=original_segment.segment_id,
            text="Modified"
        )
        
        new_transcript = self.service.apply_edit(transcript, edit)
        
        # Original transcript unchanged (immutability)
        assert transcript.segments[0].text == "Original"
        # New transcript has modified text
        assert new_transcript.segments[0].text == "Modified"
    def test_replace_empty_text(self):
        """Test replace with empty text."""
        # TODO: Should raise ValueError or delete segment?
        pass
    
    def test_replace_creates_new_segment(self):
        """Test that replace creates new segment (immutability)."""
        # TODO: Verify old segment unchanged, new segment created
        pass

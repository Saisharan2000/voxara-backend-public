"""
Tests for INSERT edit operation.

Validates InsertOp implementation.
"""
import pytest
from backend_v2.core.transcript.service import InMemoryTranscriptService
from backend_v2.core.transcript.edit_ops import InsertOp


class TestInsertOp:
    """INSERT operation test suite."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.service = InMemoryTranscriptService()
    
    def test_insert_before_segment(self):
        """Test inserting text before a segment."""
        transcript = self.service.create_from_text("Original text")
        original_seg_id = transcript.segments[0].segment_id
        
        edit = InsertOp(
            operation="INSERT",
            target_segment_id=original_seg_id,
            position="BEFORE",
            text="New text"
        )
        
        new_transcript = self.service.apply_edit(transcript, edit)
        
        assert new_transcript.version == 2
        assert len(new_transcript.segments) == 2
        assert new_transcript.segments[0].text == "New text"
        assert new_transcript.segments[1].text == "Original text"
        assert new_transcript.segments[1].segment_id == original_seg_id
    
    def test_insert_after_segment(self):
        """Test inserting text after a segment."""
        transcript = self.service.create_from_text("Original text")
        original_seg_id = transcript.segments[0].segment_id
        
        edit = InsertOp(
            operation="INSERT",
            target_segment_id=original_seg_id,
            position="AFTER",
            text="New text"
        )
        
        new_transcript = self.service.apply_edit(transcript, edit)
        
        assert new_transcript.version == 2
        assert len(new_transcript.segments) == 2
        assert new_transcript.segments[0].text == "Original text"
        assert new_transcript.segments[1].text == "New text"
    
    def test_insert_invalid_segment_id(self):
        """Test insert with non-existent segment ID."""
        transcript = self.service.create_from_text("Test")
        
        edit = InsertOp(
            operation="INSERT",
            target_segment_id="invalid-id",
            position="BEFORE",
            text="New text"
        )
        
        with pytest.raises(ValueError, match="Target segment not found"):
            self.service.apply_edit(transcript, edit)
    
    def test_insert_preserves_other_segments(self):
        """Test that insert doesn't modify other segments."""
        transcript = self.service.create_from_text("Original")
        original_segment = transcript.segments[0]
        
        edit = InsertOp(
            operation="INSERT",
            target_segment_id=original_segment.segment_id,
            position="AFTER",
            text="Added"
        )
        
        new_transcript = self.service.apply_edit(transcript, edit)
        
        # Original segment unchanged (immutability)
        assert new_transcript.segments[0].segment_id == original_segment.segment_id
        assert new_transcript.segments[0].text == original_segment.text
        assert new_transcript.segments[0].start_time == original_segment.start_time

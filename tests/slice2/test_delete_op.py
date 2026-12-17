"""
Tests for DELETE edit operation.

Validates DeleteOp implementation.
"""
import pytest
from backend_v2.core.transcript.service import InMemoryTranscriptService
from backend_v2.core.transcript.edit_ops import InsertOp, DeleteOp


class TestDeleteOp:
    """DELETE operation test suite."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.service = InMemoryTranscriptService()
    
    def test_delete_single_segment(self):
        """Test deleting a single segment."""
        # Create transcript with 2 segments
        transcript = self.service.create_from_text("First")
        seg1_id = transcript.segments[0].segment_id
        
        insert_edit = InsertOp(
            operation="INSERT",
            target_segment_id=seg1_id,
            position="AFTER",
            text="Second"
        )
        transcript = self.service.apply_edit(transcript, insert_edit)
        seg2_id = transcript.segments[1].segment_id
        
        # Delete second segment
        delete_edit = DeleteOp(
            operation="DELETE",
            segment_ids=[seg2_id]
        )
        new_transcript = self.service.apply_edit(transcript, delete_edit)
        
        assert new_transcript.version == 3
        assert len(new_transcript.segments) == 1
        assert new_transcript.segments[0].segment_id == seg1_id
        assert new_transcript.segments[0].text == "First"
    
    def test_delete_invalid_segment_id(self):
        """Test delete with non-existent segment ID."""
        transcript = self.service.create_from_text("Test")
        
        edit = DeleteOp(
            operation="DELETE",
            segment_ids=["invalid-id"]
        )
        
        with pytest.raises(ValueError, match="No segments deleted"):
            self.service.apply_edit(transcript, edit)
    
    def test_delete_all_segments(self):
        """Test deleting all segments."""
        transcript = self.service.create_from_text("Test")
        seg_id = transcript.segments[0].segment_id
        
        edit = DeleteOp(
            operation="DELETE",
            segment_ids=[seg_id]
        )
        
        with pytest.raises(ValueError, match="Cannot delete all segments"):
            self.service.apply_edit(transcript, edit)
    
    def test_delete_preserves_order(self):
        """Test that remaining segments maintain order."""
        # Create transcript with 3 segments
        transcript = self.service.create_from_text("First")
        seg1_id = transcript.segments[0].segment_id
        
        transcript = self.service.apply_edit(
            transcript,
            InsertOp("INSERT", seg1_id, "AFTER", "Second")
        )
        seg2_id = transcript.segments[1].segment_id
        
        transcript = self.service.apply_edit(
            transcript,
            InsertOp("INSERT", seg2_id, "AFTER", "Third")
        )
        seg3_id = transcript.segments[2].segment_id
        
        # Delete middle segment
        delete_edit = DeleteOp(
            operation="DELETE",
            segment_ids=[seg2_id]
        )
        new_transcript = self.service.apply_edit(transcript, delete_edit)
        
        assert len(new_transcript.segments) == 2
        assert new_transcript.segments[0].segment_id == seg1_id
        assert new_transcript.segments[0].text == "First"
        assert new_transcript.segments[1].segment_id == seg3_id
        assert new_transcript.segments[1].text == "Third"

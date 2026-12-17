"""
Tests for undo/redo functionality.

Validates undo/redo implementation and snapshot restoration.
"""
import pytest
from backend_v2.core.transcript.service import InMemoryTranscriptService
from backend_v2.core.transcript.edit_ops import InsertOp, ReplaceOp


class TestUndoRedo:
    """Undo/redo test suite."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.service = InMemoryTranscriptService()
    
    def test_undo_single_edit(self):
        """Test undoing a single edit."""
        # Create initial transcript (version 1)
        transcript = self.service.create_from_text("Original")
        original_text = transcript.segments[0].text
        
        # Apply edit (version 2)
        edit = ReplaceOp(
            operation="REPLACE",
            segment_id=transcript.segments[0].segment_id,
            text="Modified"
        )
        edited_transcript = self.service.apply_edit(transcript, edit)
        assert edited_transcript.version == 2
        assert edited_transcript.segments[0].text == "Modified"
        
        # Undo (back to version 1)
        undone_transcript = self.service.undo(edited_transcript)
        assert undone_transcript.version == 1
        assert undone_transcript.segments[0].text == original_text
    
    def test_undo_multiple_edits(self):
        """Test undoing multiple edits in sequence."""
        transcript = self.service.create_from_text("V1")
        v1_text = transcript.segments[0].text
        seg_id = transcript.segments[0].segment_id
        
        # Edit 1 (v2)
        transcript = self.service.apply_edit(
            transcript,
            ReplaceOp("REPLACE", seg_id, "V2")
        )
        assert transcript.version == 2
        
        # Edit 2 (v3)
        transcript = self.service.apply_edit(
            transcript,
            ReplaceOp("REPLACE", seg_id, "V3")
        )
        assert transcript.version == 3
        
        # Undo once (v2)
        transcript = self.service.undo(transcript)
        assert transcript.version == 2
        assert transcript.segments[0].text == "V2"
        
        # Undo again (v1)
        transcript = self.service.undo(transcript)
        assert transcript.version == 1
        assert transcript.segments[0].text == v1_text
    
    def test_redo_after_undo(self):
        """Test redoing an undone edit."""
        transcript = self.service.create_from_text("Original")
        seg_id = transcript.segments[0].segment_id
        
        # Edit
        edit = ReplaceOp("REPLACE", seg_id, "Modified")
        edited = self.service.apply_edit(transcript, edit)
        assert edited.version == 2
        
        # Undo
        undone = self.service.undo(edited)
        assert undone.version == 1
        
        # Redo
        redone = self.service.redo(undone)
        assert redone.version == 2
        assert redone.segments[0].text == "Modified"
    
    def test_undo_at_initial_version(self):
        """Test undo when at version 1."""
        transcript = self.service.create_from_text("Test")
        
        with pytest.raises(ValueError, match="Cannot undo"):
            self.service.undo(transcript)
    
    def test_redo_without_undo(self):
        """Test redo when no undo performed."""
        transcript = self.service.create_from_text("Test")
        
        with pytest.raises(ValueError, match="Cannot redo"):
            self.service.redo(transcript)
    
    def test_edit_after_undo_clears_redo(self):
        """Test that new edit after undo clears redo history."""
        transcript = self.service.create_from_text("Original")
        seg_id = transcript.segments[0].segment_id
        
        # Edit -> Undo
        edited = self.service.apply_edit(
            transcript,
            ReplaceOp("REPLACE", seg_id, "Edit1")
        )
        undone = self.service.undo(edited)
        
        # New edit (should clear redo stack)
        new_edit = self.service.apply_edit(
            undone,
            ReplaceOp("REPLACE", seg_id, "Edit2")
        )
        
        # Redo should now fail
        with pytest.raises(ValueError, match="Cannot redo"):
            self.service.redo(new_edit)
    
    def test_undo_redo_determinism(self):
        """Test that undo/redo is deterministic."""
        transcript = self.service.create_from_text("Test")
        seg_id = transcript.segments[0].segment_id
        
        # Edit
        edited = self.service.apply_edit(
            transcript,
            ReplaceOp("REPLACE", seg_id, "Modified")
        )
        
        # Undo then redo
        undone = self.service.undo(edited)
        redone = self.service.redo(undone)
        
        # Redone state should match edited state exactly
        assert redone.version == edited.version
        assert redone.segments[0].text == edited.segments[0].text
        assert redone.segments[0].segment_id == edited.segments[0].segment_id
    
    def test_snapshot_restoration_not_reexecution(self):
        """Test that undo/redo restores snapshots, not re-execute logic."""
        transcript = self.service.create_from_text("Test")
        seg_id = transcript.segments[0].segment_id
        
        # Apply edit
        edited = self.service.apply_edit(
            transcript,
            InsertOp("INSERT", seg_id, "AFTER", "Added")
        )
        new_seg_id = edited.segments[1].segment_id
        
        # Undo then redo
        undone = self.service.undo(edited)
        redone = self.service.redo(undone)
        
        # The segment_id should be SAME (snapshot), not new UUID (re-execution)
        assert redone.segments[1].segment_id == new_seg_id

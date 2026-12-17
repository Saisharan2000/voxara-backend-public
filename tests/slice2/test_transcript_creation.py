"""
Tests for transcript creation.

Validates create_from_text implementation.
"""
import pytest
from core.transcript.service import InMemoryTranscriptService


class TestTranscriptCreation:
    """Transcript creation test suite."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.service = InMemoryTranscriptService()
    
    def test_create_from_text_basic(self):
        """Test basic transcript creation from plain text."""
        text = "Hello world, this is a test."
        
        transcript = self.service.create_from_text(text)
        
        assert transcript.version == 1
        assert len(transcript.segments) == 1
        assert transcript.segments[0].text == text
        assert transcript.transcript_id is not None
        assert transcript.created_at is not None
        assert transcript.updated_at is not None
    
    def test_create_empty_text(self):
        """Test handling of empty text."""
        transcript = self.service.create_from_text("")
        
        assert transcript.version == 1
        assert len(transcript.segments) == 1
        assert transcript.segments[0].text == ""
    
    def test_transcript_segment_immutability(self):
        """Test that segments are immutable."""
        transcript = self.service.create_from_text("Test")
        segment = transcript.segments[0]
        
        # Attempt to modify segment should raise error
        with pytest.raises(Exception):
            segment.text = "Modified"
    
    def test_version_initialization(self):
        """Test version starts at 1."""
        transcript = self.service.create_from_text("Test")
        
        assert transcript.version == 1
        assert transcript.created_at == transcript.updated_at
    
    def test_segment_ids_unique(self):
        """Test that segment IDs are unique."""
        transcript1 = self.service.create_from_text("Test 1")
        transcript2 = self.service.create_from_text("Test 2")
        
        assert transcript1.segments[0].segment_id != transcript2.segments[0].segment_id
    
    def test_transcript_ids_unique(self):
        """Test that transcript IDs are unique."""
        transcript1 = self.service.create_from_text("Test 1")
        transcript2 = self.service.create_from_text("Test 2")
        
        assert transcript1.transcript_id != transcript2.transcript_id

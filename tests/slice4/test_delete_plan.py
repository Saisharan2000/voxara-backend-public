"""
Tests for DELETE plan generation.

Test bucket: Utterances that should generate delete plans.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pytest
from datetime import datetime
from core.agents.editing.rule_based_agent import RuleBasedEditingAgent
from core.agents.editing.edit_plan import EditPlan, EditPlanFailure
from core.transcript.models import Transcript, TranscriptSegment


class TestDeletePlanGeneration:
    """DELETE plan test suite."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.agent = RuleBasedEditingAgent()
        
        # Create test transcript with 3 segments
        self.segments = [
            TranscriptSegment(
                segment_id="seg_1",
                text="First sentence",
                start_time=0.0,
                end_time=1.0
            ),
            TranscriptSegment(
                segment_id="seg_2",
                text="Second sentence",
                start_time=1.0,
                end_time=2.0
            ),
            TranscriptSegment(
                segment_id="seg_3",
                text="Third sentence",
                start_time=2.0,
                end_time=3.0
            )
        ]
        
        self.transcript = Transcript(
            transcript_id="test_1",
            segments=self.segments,
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
    
    def test_delete_last_sentence(self):
        """Test 'delete last sentence' generates DELETE plan."""
        result = self.agent.generate_plan(
            "Delete the last sentence",
            self.transcript,
            []
        )
        
        assert isinstance(result, EditPlan)
        assert result.operation == "DELETE"
        assert result.target_segment_id == "seg_3"
        assert result.text is None
        assert result.position is None
        assert len(result.rationale) > 0
        assert "last segment" in result.rationale.lower()
    
    def test_delete_keyword_variations(self):
        """Test various delete keyword phrasings."""
        test_cases = [
            "Delete the last sentence",
            "delete last line",
            "DELETE THE PARAGRAPH"
        ]
        
        for utterance in test_cases:
            result = self.agent.generate_plan(utterance, self.transcript, [])
            assert isinstance(result, EditPlan)
            assert result.operation == "DELETE"
    
    def test_delete_with_empty_transcript(self):
        """Test delete command on empty transcript fails."""
        empty_transcript = Transcript(
            transcript_id="empty",
            segments=[],
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        
        result = self.agent.generate_plan(
            "Delete the last sentence",
            empty_transcript,
            []
        )
        
        assert isinstance(result, EditPlanFailure)
        assert "empty" in result.reason.lower()
        assert result.needs_user_clarification == False
    
    def test_remove_keyword_synonym(self):
        """Test 'remove' keyword treated as DELETE."""
        result = self.agent.generate_plan(
            "Remove the last paragraph",
            self.transcript,
            []
        )
        
        assert isinstance(result, EditPlan)
        assert result.operation == "DELETE"
        assert result.target_segment_id == "seg_3"


class TestDeletePlanDeterminism:
    """Determinism tests for DELETE plans."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.agent = RuleBasedEditingAgent()
        
        segments = [
            TranscriptSegment("seg_1", "Test", 0.0, 1.0)
        ]
        
        self.transcript = Transcript(
            transcript_id="test",
            segments=segments,
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
    
    def test_same_input_same_plan(self):
        """Test same input generates identical plans."""
        result1 = self.agent.generate_plan("Delete last", self.transcript, [])
        result2 = self.agent.generate_plan("Delete last", self.transcript, [])
        result3 = self.agent.generate_plan("Delete last", self.transcript, [])
        
        assert result1.operation == result2.operation == result3.operation
        assert result1.target_segment_id == result2.target_segment_id == result3.target_segment_id
        assert result1.rationale == result2.rationale == result3.rationale
    
    def test_rationale_non_empty(self):
        """Test all DELETE plans have non-empty rationale."""
        test_cases = [
            "Delete the last sentence",
            "Remove this",
            "delete"
        ]
        
        for utterance in test_cases:
            result = self.agent.generate_plan(utterance, self.transcript, [])
            if isinstance(result, EditPlan):
                assert len(result.rationale) > 0
                assert result.rationale != ""

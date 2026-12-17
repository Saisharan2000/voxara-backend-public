"""
Tests for REPLACE plan generation.

Test bucket: Utterances that should generate replace plans.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pytest
from datetime import datetime
from core.agents.editing.rule_based_agent import RuleBasedEditingAgent
from core.agents.editing.edit_plan import EditPlan, EditPlanFailure
from core.transcript.models import Transcript, TranscriptSegment


class TestReplacePlanGeneration:
    """REPLACE plan test suite."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.agent = RuleBasedEditingAgent()
        
        segments = [
            TranscriptSegment("seg_1", "First", 0.0, 1.0),
            TranscriptSegment("seg_2", "Second", 1.0, 2.0)
        ]
        
        self.transcript = Transcript(
            transcript_id="test",
            segments=segments,
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
    
    def test_replace_with_explicit_text(self):
        """Test explicit replace command."""
        result = self.agent.generate_plan(
            "Replace this with quarterly revenue",
            self.transcript,
            []
        )
        
        assert isinstance(result, EditPlan)
        assert result.operation == "REPLACE"
        assert result.target_segment_id == "seg_2"
        assert result.text == "quarterly revenue"
        assert result.position is None
        assert len(result.rationale) > 0
    
    def test_replace_last_sentence(self):
        """Test replace targeting last sentence."""
        result = self.agent.generate_plan(
            "Replace the last sentence with conclusion",
            self.transcript,
            []
        )
        
        assert isinstance(result, EditPlan)
        assert result.operation == "REPLACE"
        assert result.target_segment_id == "seg_2"
        assert result.text == "conclusion"
    
    def test_change_keyword_synonym(self):
        """Test 'change' keyword treated as REPLACE."""
        result = self.agent.generate_plan(
            "Change this to past tense",
            self.transcript,
            []
        )
        
        assert isinstance(result, EditPlan)
        assert result.operation == "REPLACE"
        assert result.text == "past tense"
    
    def test_replace_without_replacement_text(self):
        """Test replace without replacement text fails."""
        result = self.agent.generate_plan(
            "Replace the last sentence",
            self.transcript,
            []
        )
        
        assert isinstance(result, EditPlanFailure)
        assert "missing" in result.reason.lower() or "replacement" in result.reason.lower()
        assert result.needs_user_clarification == True
    
    def test_replace_with_empty_transcript(self):
        """Test replace on empty transcript fails."""
        empty_transcript = Transcript(
            transcript_id="empty",
            segments=[],
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        
        result = self.agent.generate_plan(
            "Replace this with text",
            empty_transcript,
            []
        )
        
        assert isinstance(result, EditPlanFailure)
        assert "empty" in result.reason.lower()
        assert result.needs_user_clarification == False


class TestReplacePlanDeterminism:
    """Determinism tests for REPLACE plans."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.agent = RuleBasedEditingAgent()
        
        segments = [TranscriptSegment("seg_1", "Test", 0.0, 1.0)]
        self.transcript = Transcript(
            transcript_id="test",
            segments=segments,
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
    
    def test_same_input_same_plan(self):
        """Test same input generates identical plans."""
        utterance = "Replace this with new text"
        
        result1 = self.agent.generate_plan(utterance, self.transcript, [])
        result2 = self.agent.generate_plan(utterance, self.transcript, [])
        
        assert result1.operation == result2.operation
        assert result1.target_segment_id == result2.target_segment_id
        assert result1.text == result2.text
        assert result1.rationale == result2.rationale
    
    def test_text_extraction_accuracy(self):
        """Test replacement text extracted correctly."""
        test_cases = [
            ("Replace with alpha", "alpha"),
            ("Replace this with beta gamma", "beta gamma"),
            ("Change to delta", "delta")
        ]
        
        for utterance, expected_text in test_cases:
            result = self.agent.generate_plan(utterance, self.transcript, [])
            if isinstance(result, EditPlan):
                assert result.text == expected_text

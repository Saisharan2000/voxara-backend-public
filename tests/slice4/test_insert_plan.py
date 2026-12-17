"""
Tests for INSERT plan generation.

Test bucket: Utterances that should generate insert plans.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pytest
from datetime import datetime
from core.agents.editing.rule_based_agent import RuleBasedEditingAgent
from core.agents.editing.edit_plan import EditPlan, EditPlanFailure
from core.transcript.models import Transcript, TranscriptSegment


class TestInsertPlanGeneration:
    """INSERT plan test suite."""
    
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
    
    def test_insert_with_explicit_text(self):
        """Test insert with explicit text."""
        result = self.agent.generate_plan(
            "Insert heading here",
            self.transcript,
            []
        )
        
        assert isinstance(result, EditPlan)
        assert result.operation == "INSERT"
        assert result.target_segment_id == "seg_2"
        assert result.position == "AFTER"
        assert result.text == "heading here"
        assert len(result.rationale) > 0
    
    def test_insert_keyword_variations(self):
        """Test various insert keyword phrasings."""
        test_cases = [
            ("Insert summary", "summary"),
            ("insert conclusion", "conclusion"),
            ("INSERT HEADING", "heading")
        ]
        
        for utterance, expected_text in test_cases:
            result = self.agent.generate_plan(utterance, self.transcript, [])
            assert isinstance(result, EditPlan)
            assert result.operation == "INSERT"
            assert expected_text in result.text.lower()
    
    def test_add_keyword_synonym(self):
        """Test 'add' keyword treated as INSERT."""
        result = self.agent.generate_plan(
            "Add a note here",
            self.transcript,
            []
        )
        
        assert isinstance(result, EditPlan)
        assert result.operation == "INSERT"
        assert "note here" in result.text.lower()
    
    def test_insert_without_text(self):
        """Test insert without content fails."""
        result = self.agent.generate_plan(
            "Insert",
            self.transcript,
            []
        )
        
        assert isinstance(result, EditPlanFailure)
        assert "missing" in result.reason.lower() or "text" in result.reason.lower()
        assert result.needs_user_clarification == True
    
    def test_insert_with_empty_transcript(self):
        """Test insert on empty transcript fails."""
        empty_transcript = Transcript(
            transcript_id="empty",
            segments=[],
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        
        result = self.agent.generate_plan(
            "Insert heading",
            empty_transcript,
            []
        )
        
        assert isinstance(result, EditPlanFailure)
        assert "empty" in result.reason.lower() or "insertion point" in result.reason.lower()
        assert result.needs_user_clarification == True


class TestInsertPlanDeterminism:
    """Determinism tests for INSERT plans."""
    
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
        utterance = "Insert new text"
        
        result1 = self.agent.generate_plan(utterance, self.transcript, [])
        result2 = self.agent.generate_plan(utterance, self.transcript, [])
        
        assert result1.operation == result2.operation
        assert result1.target_segment_id == result2.target_segment_id
        assert result1.position == result2.position
        assert result1.text == result2.text
    
    def test_position_correctness(self):
        """Test position field always correct for INSERT."""
        test_cases = [
            "Insert alpha",
            "Add beta",
            "insert gamma"
        ]
        
        for utterance in test_cases:
            result = self.agent.generate_plan(utterance, self.transcript, [])
            if isinstance(result, EditPlan):
                assert result.position in ["BEFORE", "AFTER"]
                assert result.position is not None

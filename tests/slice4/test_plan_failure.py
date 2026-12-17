"""
Tests for EditPlanFailure cases.

Test bucket: Utterances that should fail explicitly rather than guess.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pytest
from datetime import datetime
from core.agents.editing.rule_based_agent import RuleBasedEditingAgent
from core.agents.editing.edit_plan import EditPlan, EditPlanFailure
from core.transcript.models import Transcript, TranscriptSegment


class TestPlanFailureCases:
    """EditPlanFailure test suite."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.agent = RuleBasedEditingAgent()
        
        segments = [
            TranscriptSegment("seg_1", "Content", 0.0, 1.0)
        ]
        
        self.transcript = Transcript(
            transcript_id="test",
            segments=segments,
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        
        self.empty_transcript = Transcript(
            transcript_id="empty",
            segments=[],
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
    
    def test_ambiguous_intent(self):
        """Test ambiguous utterance fails."""
        result = self.agent.generate_plan(
            "Fix that",
            self.transcript,
            []
        )
        
        assert isinstance(result, EditPlanFailure)
        assert len(result.reason) > 0
        assert result.needs_user_clarification == True
    
    def test_empty_transcript_delete(self):
        """Test delete on empty transcript fails gracefully."""
        result = self.agent.generate_plan(
            "Delete the last sentence",
            self.empty_transcript,
            []
        )
        
        assert isinstance(result, EditPlanFailure)
        assert "empty" in result.reason.lower()
        assert result.needs_user_clarification == False
    
    def test_empty_transcript_replace(self):
        """Test replace on empty transcript fails gracefully."""
        result = self.agent.generate_plan(
            "Replace with text",
            self.empty_transcript,
            []
        )
        
        assert isinstance(result, EditPlanFailure)
        assert "empty" in result.reason.lower()
        assert result.needs_user_clarification == False
    
    def test_empty_transcript_insert(self):
        """Test insert on empty transcript fails gracefully."""
        result = self.agent.generate_plan(
            "Insert heading",
            self.empty_transcript,
            []
        )
        
        assert isinstance(result, EditPlanFailure)
        assert result.needs_user_clarification == True
    
    def test_unclear_edit_command(self):
        """Test unclear editing intent fails."""
        result = self.agent.generate_plan(
            "Make it better",
            self.transcript,
            []
        )
        
        assert isinstance(result, EditPlanFailure)
        assert result.needs_user_clarification == True
    
    def test_missing_replacement_text(self):
        """Test replace without replacement text fails."""
        result = self.agent.generate_plan(
            "Replace the last sentence",
            self.transcript,
            []
        )
        
        assert isinstance(result, EditPlanFailure)
        assert "missing" in result.reason.lower() or "replacement" in result.reason.lower()
        assert result.needs_user_clarification == True
    
    def test_missing_insert_text(self):
        """Test insert without text fails."""
        result = self.agent.generate_plan(
            "Insert",
            self.transcript,
            []
        )
        
        assert isinstance(result, EditPlanFailure)
        assert "missing" in result.reason.lower() or "text" in result.reason.lower()
        assert result.needs_user_clarification == True


class TestFailureContract:
    """Tests for EditPlanFailure contract adherence."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.agent = RuleBasedEditingAgent()
        
        self.transcript = Transcript(
            transcript_id="test",
            segments=[TranscriptSegment("seg_1", "Test", 0.0, 1.0)],
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
    
    def test_failure_always_has_reason(self):
        """Test all failures have non-empty reason."""
        test_cases = [
            "Fix that",
            "Make it nice",
            "Improve this",
            "Update"
        ]
        
        for utterance in test_cases:
            result = self.agent.generate_plan(utterance, self.transcript, [])
            if isinstance(result, EditPlanFailure):
                assert len(result.reason) > 0
                assert result.reason != ""
    
    def test_clarification_flag_consistency(self):
        """Test needs_user_clarification flag is consistent."""
        # System limitation (empty transcript) - False
        empty_transcript = Transcript(
            transcript_id="empty",
            segments=[],
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        
        result = self.agent.generate_plan("Delete last", empty_transcript, [])
        if isinstance(result, EditPlanFailure):
            assert result.needs_user_clarification == False
        
        # User can clarify - True
        result = self.agent.generate_plan("Fix it", self.transcript, [])
        if isinstance(result, EditPlanFailure):
            assert result.needs_user_clarification == True
    
    def test_no_silent_failures(self):
        """Test agent never returns None or raises exceptions."""
        test_cases = [
            "",
            "   ",
            "asdf qwerty",
            "123 456",
            "Fix that",
            "Delete",
            "Replace",
            "Insert"
        ]
        
        for utterance in test_cases:
            result = self.agent.generate_plan(utterance, self.transcript, [])
            assert result is not None
            assert isinstance(result, (EditPlan, EditPlanFailure))
    
    def test_always_returns_plan_or_failure(self):
        """Test result is always EditPlan or EditPlanFailure."""
        test_cases = [
            "Delete last",
            "Replace with text",
            "Insert heading",
            "Unknown command"
        ]
        
        for utterance in test_cases:
            result = self.agent.generate_plan(utterance, self.transcript, [])
            assert isinstance(result, (EditPlan, EditPlanFailure))

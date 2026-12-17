"""
Tests for EDIT_COMMAND intent classification.

Test bucket: Utterances that command edits to existing text.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pytest
from core.routing.rule_based_router import RuleBasedUtteranceRouter
from core.routing.intents import UtteranceIntent


class TestEditCommandIntent:
    """EDIT_COMMAND intent test suite."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.router = RuleBasedUtteranceRouter()
    
    def test_delete_command_with_transcript(self):
        """Test delete command classified as edit with active transcript."""
        result = self.router.classify(
            "Delete the last sentence",
            "en-US",
            has_active_transcript=True
        )
        
        assert result.intent == UtteranceIntent.EDIT_COMMAND
        assert result.confidence >= 0.8
        assert any("edit_keyword:delete" in s for s in result.signals)
    
    def test_delete_command_without_transcript(self):
        """Test delete command NOT classified as edit without transcript."""
        result = self.router.classify(
            "Delete the last sentence",
            "en-US",
            has_active_transcript=False
        )
        
        # Should fall back to DICTATION when no active transcript
        assert result.intent == UtteranceIntent.DICTATION
    
    def test_replace_command(self):
        """Test replace command classified as edit."""
        result = self.router.classify(
            "Replace contract with agreement",
            "en-US",
            has_active_transcript=True
        )
        
        assert result.intent == UtteranceIntent.EDIT_COMMAND
        assert any("edit_keyword:replace" in s for s in result.signals)
    
    def test_rewrite_command(self):
        """Test rewrite command classified as edit."""
        result = self.router.classify(
            "Rewrite this paragraph more formally",
            "en-US",
            has_active_transcript=True
        )
        
        assert result.intent == UtteranceIntent.EDIT_COMMAND
    
    def test_remove_command(self):
        """Test remove command classified as edit."""
        result = self.router.classify(
            "Remove the second paragraph",
            "en-US",
            has_active_transcript=True
        )
        
        assert result.intent == UtteranceIntent.EDIT_COMMAND
    
    def test_change_command(self):
        """Test change command classified as edit."""
        result = self.router.classify(
            "Change this to past tense",
            "en-US",
            has_active_transcript=True
        )
        
        assert result.intent == UtteranceIntent.EDIT_COMMAND
    
    def test_insert_command(self):
        """Test insert command classified as edit."""
        result = self.router.classify(
            "Insert a comma after the first clause",
            "en-US",
            has_active_transcript=True
        )
        
        assert result.intent == UtteranceIntent.EDIT_COMMAND
    
    def test_fix_command(self):
        """Test fix command classified as edit."""
        result = self.router.classify(
            "Fix the grammar in this sentence",
            "en-US",
            has_active_transcript=True
        )
        
        assert result.intent == UtteranceIntent.EDIT_COMMAND

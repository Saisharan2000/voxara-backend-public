"""
Tests for APP_COMMAND intent classification.

Test bucket: Utterances controlling the application itself.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pytest
from core.routing.rule_based_router import RuleBasedUtteranceRouter
from core.routing.intents import UtteranceIntent


class TestAppCommandIntent:
    """APP_COMMAND intent test suite."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.router = RuleBasedUtteranceRouter()
    
    def test_undo_command(self):
        """Test undo command classified as app command."""
        result = self.router.classify("Undo that", "en-US")
        
        assert result.intent == UtteranceIntent.APP_COMMAND
        assert result.confidence >= 0.8
        assert any("app_keyword:undo" in s for s in result.signals)
    
    def test_undo_single_word(self):
        """Test single-word undo as app command (highest priority)."""
        result = self.router.classify("Undo", "en-US")
        
        assert result.intent == UtteranceIntent.APP_COMMAND
    
    def test_redo_command(self):
        """Test redo command classified as app command."""
        result = self.router.classify("Redo", "en-US")
        
        assert result.intent == UtteranceIntent.APP_COMMAND
    
    def test_export_command(self):
        """Test export command classified as app command."""
        result = self.router.classify("Export this transcript", "en-US")
        
        assert result.intent == UtteranceIntent.APP_COMMAND
        assert any("app_keyword:export" in s for s in result.signals)
    
    def test_stop_command(self):
        """Test stop listening command classified as app command."""
        result = self.router.classify("Stop listening", "en-US")
        
        assert result.intent == UtteranceIntent.APP_COMMAND
    
    def test_start_command(self):
        """Test start command classified as app command."""
        result = self.router.classify("Start dictation", "en-US")
        
        assert result.intent == UtteranceIntent.APP_COMMAND
    
    def test_switch_mode_command(self):
        """Test mode switching classified as app command."""
        result = self.router.classify("Switch to edit mode", "en-US")
        
        assert result.intent == UtteranceIntent.APP_COMMAND

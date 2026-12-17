"""
Tests for UNKNOWN intent classification.

Test bucket: Utterances that should be classified as unknown.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pytest
from core.routing.rule_based_router import RuleBasedUtteranceRouter
from core.routing.intents import UtteranceIntent


class TestUnknownIntent:
    """UNKNOWN intent test suite."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.router = RuleBasedUtteranceRouter()
    
    def test_ambiguous_short_phrase(self):
        """Test very short/ambiguous phrase as unknown."""
        result = self.router.classify("Ok", "en-US")
        
        assert result.intent == UtteranceIntent.UNKNOWN
        assert result.confidence < 0.5
        assert "too_short" in result.signals
    
    def test_single_letter(self):
        """Test single letter as unknown."""
        result = self.router.classify("A", "en-US")
        
        assert result.intent == UtteranceIntent.UNKNOWN
    
    def test_punctuation_only(self):
        """Test punctuation-only as unknown."""
        result = self.router.classify("...", "en-US")
        
        assert result.intent == UtteranceIntent.UNKNOWN
        assert "no_tokens" in result.signals
    
    def test_empty_input(self):
        """Test empty input as unknown."""
        result = self.router.classify("", "en-US")
        
        assert result.intent == UtteranceIntent.UNKNOWN
    
    def test_whitespace_only(self):
        """Test whitespace-only as unknown."""
        result = self.router.classify("   ", "en-US")
        
        assert result.intent == UtteranceIntent.UNKNOWN
    
    def test_numbers_only(self):
        """Test numbers-only as unknown."""
        result = self.router.classify("123 456", "en-US")
        
        assert result.intent == UtteranceIntent.UNKNOWN
        assert "no_tokens" in result.signals


class TestDeterminism:
    """Determinism and confidence tests."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.router = RuleBasedUtteranceRouter()
    
    def test_determinism_same_output(self):
        """Test that same input produces same output."""
        text = "Delete the last sentence"
        
        result1 = self.router.classify(text, "en-US", True)
        result2 = self.router.classify(text, "en-US", True)
        result3 = self.router.classify(text, "en-US", True)
        
        assert result1.intent == result2.intent == result3.intent
        assert result1.confidence == result2.confidence == result3.confidence
        assert result1.signals == result2.signals == result3.signals
    
    def test_confidence_never_exceeds_one(self):
        """Test confidence never > 1.0."""
        test_cases = [
            "Undo",
            "Delete this",
            "What did I say?",
            "The meeting was productive"
        ]
        
        for text in test_cases:
            result = self.router.classify(text, "en-US")
            assert 0.0 <= result.confidence <= 1.0
    
    def test_signals_non_empty_high_confidence(self):
        """Test signals are non-empty when confidence >= 0.6."""
        result = self.router.classify("Delete the last paragraph", "en-US", True)
        
        if result.confidence >= 0.6:
            assert len(result.signals) > 0
    
    def test_different_context_different_output(self):
        """Test that context affects classification correctly."""
        text = "Delete this sentence"
        
        result_with_transcript = self.router.classify(text, "en-US", True)
        result_without_transcript = self.router.classify(text, "en-US", False)
        
        assert result_with_transcript.intent == UtteranceIntent.EDIT_COMMAND
        assert result_without_transcript.intent == UtteranceIntent.DICTATION

"""
Tests for DICTATION intent classification.

Test bucket: Utterances that should be classified as dictation.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pytest
from core.routing.rule_based_router import RuleBasedUtteranceRouter
from core.routing.intents import UtteranceIntent


class TestDictationIntent:
    """DICTATION intent test suite."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.router = RuleBasedUtteranceRouter()
    
    def test_simple_content_sentence(self):
        """Test simple content sentence classified as dictation."""
        result = self.router.classify(
            "This meeting discussed quarterly revenue",
            "en-US"
        )
        
        assert result.intent == UtteranceIntent.DICTATION
        assert result.confidence >= 0.5
        assert "default_dictation" in result.signals
    
    def test_narrative_content(self):
        """Test narrative content classified as dictation."""
        result = self.router.classify(
            "The patient presented with shortness of breath",
            "en-US"
        )
        
        assert result.intent == UtteranceIntent.DICTATION
        assert result.confidence >= 0.5
    
    def test_descriptive_statement(self):
        """Test descriptive statement classified as dictation."""
        result = self.router.classify(
            "The sky is blue and the weather is nice",
            "en-US"
        )
        
        assert result.intent == UtteranceIntent.DICTATION
        assert result.confidence >= 0.5
    
    def test_long_paragraph(self):
        """Test long-form content classified as dictation."""
        result = self.router.classify(
            "The project timeline has been extended by two weeks to accommodate the additional testing requirements that were identified during the review process",
            "en-US"
        )
        
        assert result.intent == UtteranceIntent.DICTATION
    
    def test_technical_content(self):
        """Test technical/specialized content as dictation."""
        result = self.router.classify(
            "The algorithm complexity is O(n log n)",
            "en-US"
        )
        
        assert result.intent == UtteranceIntent.DICTATION

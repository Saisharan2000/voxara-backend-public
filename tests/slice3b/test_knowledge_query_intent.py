"""
Tests for KNOWLEDGE_QUERY intent classification.

Test bucket: Utterances seeking information or answers.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pytest
from core.routing.rule_based_router import RuleBasedUtteranceRouter
from core.routing.intents import UtteranceIntent


class TestKnowledgeQueryIntent:
    """KNOWLEDGE_QUERY intent test suite."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.router = RuleBasedUtteranceRouter()
    
    def test_what_question(self):
        """Test 'what' question classified as knowledge query."""
        result = self.router.classify(
            "What did I say about contracts yesterday?",
            "en-US"
        )
        
        assert result.intent == UtteranceIntent.KNOWLEDGE_QUERY
        assert result.confidence >= 0.7
        assert any("question_starter:what" in s for s in result.signals)
    
    def test_why_question(self):
        """Test 'why' question classified as knowledge query."""
        result = self.router.classify(
            "Why did we choose this approach?",
            "en-US"
        )
        
        assert result.intent == UtteranceIntent.KNOWLEDGE_QUERY
        assert any("question_starter:why" in s for s in result.signals)
    
    def test_how_question(self):
        """Test 'how' question classified as knowledge query."""
        result = self.router.classify(
            "How does this work?",
            "en-US"
        )
        
        assert result.intent == UtteranceIntent.KNOWLEDGE_QUERY
    
    def test_explain_request(self):
        """Test explain request classified as knowledge query."""
        result = self.router.classify(
            "Explain this section",
            "en-US"
        )
        
        assert result.intent == UtteranceIntent.KNOWLEDGE_QUERY
        assert any("question_starter:explain" in s for s in result.signals)
    
    def test_summarize_request(self):
        """Test summarize request classified as knowledge query."""
        result = self.router.classify(
            "Summarize the meeting",
            "en-US"
        )
        
        assert result.intent == UtteranceIntent.KNOWLEDGE_QUERY
    
    def test_find_request(self):
        """Test find/search request classified as knowledge query."""
        result = self.router.classify(
            "Find my notes about project alpha",
            "en-US"
        )
        
        assert result.intent == UtteranceIntent.KNOWLEDGE_QUERY
        assert any("knowledge_phrase:find" in s for s in result.signals)
    
    def test_search_request(self):
        """Test search request classified as knowledge query."""
        result = self.router.classify(
            "Search my transcripts for mentions of budget",
            "en-US"
        )
        
        assert result.intent == UtteranceIntent.KNOWLEDGE_QUERY
        assert any("knowledge_phrase:search" in s for s in result.signals)

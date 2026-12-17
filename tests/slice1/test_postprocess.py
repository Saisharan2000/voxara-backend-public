"""
Tests for post-processing pipeline.

Validates deterministic transformations.
"""
import pytest
from core.postprocess.pipeline import DefaultPostProcessor


class TestPostProcessing:
    """Post-processing test suite."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.processor = DefaultPostProcessor()
    
    def test_normalize_whitespace(self):
        """Test whitespace normalization is deterministic."""
        text = "Hello    world  \n\n\n  test"
        result = self.processor.process(text, "en-US")
        
        assert "    " not in result.text
        assert result.text == "Hello world\ntest"
        assert "normalize_whitespace" in result.applied_rules
    
    def test_fix_punctuation(self):
        """Test punctuation fixes are deterministic."""
        text = "Hello , world .How are you ?"
        result = self.processor.process(text, "en-US")
        
        assert result.text == "Hello, world. How are you?"
        assert "fix_punctuation" in result.applied_rules
    
    def test_determinism(self):
        """Test same input → same output every time."""
        text = "Test  text   with   spaces ."
        
        result1 = self.processor.process(text, "en-US")
        result2 = self.processor.process(text, "en-US")
        result3 = self.processor.process(text, "en-US")
        
        assert result1.text == result2.text == result3.text
        assert result1.applied_rules == result2.applied_rules == result3.applied_rules
    
    def test_empty_input(self):
        """Test empty input handling."""
        result = self.processor.process("", "en-US")
        assert result.text == ""
        assert isinstance(result.applied_rules, list)

"""
Post-processing pipeline implementation.

Pure, deterministic text transformations.
"""
import re
import time
from .interface import PostProcessResult


class DefaultPostProcessor:
    """
    Default post-processing pipeline.
    
    Rules:
    - Input → output only
    - No file I/O
    - No learning
    - No datasets
    - No randomness
    """
    
    def process(self, raw_text: str, language: str) -> PostProcessResult:
        """
        Apply deterministic normalization and corrections.
        
        Args:
            raw_text: Raw transcript from STT
            language: Detected language code
            
        Returns:
            PostProcessResult: Cleaned text with applied rules
        """
        start_time = time.perf_counter()
        
        text = raw_text
        applied = []
        
        # Step 1: Normalize whitespace
        text, rules = self._normalize_whitespace(text)
        applied.extend(rules)
        
        # Step 2: Normalize numbers
        text, rules = self._normalize_numbers(text)
        applied.extend(rules)
        
        # Step 3: Basic punctuation fixes
        text, rules = self._fix_punctuation(text)
        applied.extend(rules)
        
        # Step 4: Language-specific corrections (placeholder)
        text, rules = self._language_corrections(text, language)
        applied.extend(rules)
        
        elapsed = time.perf_counter() - start_time
        print(f"[PostProcess] Processed in {elapsed:.3f}s")
        
        return PostProcessResult(text=text, applied_rules=applied)
    
    def _normalize_whitespace(self, text: str) -> tuple[str, list[str]]:
        """Remove extra whitespace and normalize line breaks."""
        original = text
        
        # Collapse multiple spaces
        text = re.sub(r' +', ' ', text)
        
        # Collapse multiple newlines
        text = re.sub(r'\n+', '\n', text)
        
        # Trim
        text = text.strip()
        
        rules = []
        if text != original:
            rules.append("normalize_whitespace")
        
        return text, rules
    
    def _normalize_numbers(self, text: str) -> tuple[str, list[str]]:
        """Normalize number representations (placeholder)."""
        # Placeholder for number normalization
        # e.g., "twenty three" → "23"
        return text, []
    
    def _fix_punctuation(self, text: str) -> tuple[str, list[str]]:
        """Fix common punctuation issues."""
        original = text
        rules = []
        
        # Remove space before punctuation
        text = re.sub(r' +([.,!?;:])', r'\1', text)
        
        # Ensure space after punctuation (except at end)
        text = re.sub(r'([.,!?;:])([^\s])', r'\1 \2', text)
        
        if text != original:
            rules.append("fix_punctuation")
        
        return text, rules
    
    def _language_corrections(self, text: str, language: str) -> tuple[str, list[str]]:
        """Apply language-specific corrections (placeholder)."""
        # Placeholder for phonetic corrections, dialect handling, etc.
        # This is where unused datasets later become tests
        return text, []

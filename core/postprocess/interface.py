"""
Post-processing contracts.

Deterministic text normalization and correction.
"""
from typing import Protocol
from dataclasses import dataclass


@dataclass
class PostProcessResult:
    """Post-processed transcript result."""
    text: str
    applied_rules: list[str]


class PostProcessor(Protocol):
    """
    Deterministic post-processing pipeline.
    
    Why this matters:
    - Makes accuracy work auditable
    - Makes results testable
    - Makes improvements measurable
    - Makes logic reusable
    
    Design rules:
    - Must be pure and deterministic
    - No file I/O
    - No learning
    - No datasets at runtime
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
        ...

"""
Speech-to-Text (STT) contracts.

Stateless transcription interface.
"""
from typing import Protocol
from dataclasses import dataclass


@dataclass
class STTResult:
    """Raw STT output."""
    text: str
    language: str
    confidence: float


class STTEngine(Protocol):
    """
    Stateless speech-to-text engine.
    
    Key insight: STT does ONE thing: audio → raw text
    
    Design rules:
    - Must be stateless
    - Must NOT post-process
    - Must NOT store results
    - No retry logic
    - No phonetics
    - No formatting
    """
    
    def transcribe(self, audio_path: str) -> STTResult:
        """
        Perform speech-to-text on the given audio file.
        
        Args:
            audio_path: Path to audio file
            
        Returns:
            STTResult: Raw transcript with metadata
            
        Raises:
            Exception: If transcription fails
        """
        ...

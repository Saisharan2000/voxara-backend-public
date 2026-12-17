"""
Audio ingestion contracts.

Defines WHAT audio ingestion is, not HOW it's stored.
"""
from typing import Protocol
from dataclasses import dataclass


@dataclass
class AudioInput:
    """Normalized audio input reference."""
    path: str
    format: str
    duration_seconds: float
    sample_rate: int


class AudioIngestionService(Protocol):
    """
    Audio validation and normalization service.
    
    Design rules:
    - Does NOT read transcript
    - Does NOT call STT
    - Does NOT store anything permanently
    - Only validates and normalizes audio metadata
    """
    
    def validate(self, audio_path: str) -> AudioInput:
        """
        Validates audio format, duration, sample rate.
        Returns a normalized AudioInput reference.
        Must NOT decode audio fully or store it.
        
        Args:
            audio_path: Path to audio file
            
        Returns:
            AudioInput: Validated and normalized audio reference
            
        Raises:
            ValueError: If audio is invalid or unsupported
        """
        ...

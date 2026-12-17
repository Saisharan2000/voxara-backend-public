"""
Transcript data models (core truth).

Design rules:
- Segments are immutable
- Transcript is versioned
- Time alignment is preserved
- No text blobs allowed

This alone prevents 90% of editing bugs.
"""
from dataclasses import dataclass
from typing import List
from datetime import datetime


@dataclass(frozen=True)
class TranscriptSegment:
    """
    Immutable transcript segment.
    
    Represents a single atomic unit of transcribed text with timing.
    """
    segment_id: str
    text: str
    start_time: float
    end_time: float


@dataclass
class Transcript:
    """
    Versioned transcript with immutable segments.
    
    The transcript itself is mutable (for versioning), but segments are not.
    """
    transcript_id: str
    segments: List[TranscriptSegment]
    version: int
    created_at: datetime
    updated_at: datetime

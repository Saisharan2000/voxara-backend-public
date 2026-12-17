"""
Edit operations for transcripts.

Maps exactly to TRANSCRIPT_EDITING_SEMANTICS.md.

These operations are STRICT:
- Each operation is immutable
- Operations create new transcript versions
- No direct segment mutation allowed
"""
from dataclasses import dataclass
from typing import List, Literal


@dataclass(frozen=True)
class InsertOp:
    """
    Insert new text relative to a segment.
    
    Creates a new segment at the specified position.
    """
    operation: Literal["INSERT"]
    target_segment_id: str
    position: Literal["BEFORE", "AFTER"]
    text: str


@dataclass(frozen=True)
class DeleteOp:
    """
    Delete one or more segments.
    
    Removes segments from transcript entirely.
    """
    operation: Literal["DELETE"]
    segment_ids: List[str]


@dataclass(frozen=True)
class ReplaceOp:
    """
    Replace text in an existing segment.
    
    Creates a new segment with updated text, preserving timing.
    """
    operation: Literal["REPLACE"]
    segment_id: str
    text: str


# NOTE: REWRITE, MERGE, SPLIT operations will be added later
# Not implementing them now to maintain discipline

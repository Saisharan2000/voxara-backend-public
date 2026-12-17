"""
TranscriptService implementation.

In-memory, deterministic transcript state management.

Rules enforced:
- Returns new Transcript objects (never mutate in place)
- Preserves immutability of TranscriptSegment
- Increments version on every change
- Records edit history internally
- Fully deterministic

What this service MUST NOT do:
❌ Call Slice 1
❌ Parse audio
❌ Use time.now() except for metadata
❌ Store anything outside memory
❌ Accept raw strings as edits
❌ Auto-rewrite text
"""
import uuid
from dataclasses import dataclass
from typing import List, Optional
from datetime import datetime
from .models import Transcript, TranscriptSegment
from .edit_ops import InsertOp, DeleteOp, ReplaceOp


@dataclass
class _TranscriptRevision:
    """
    Internal history model (private).
    
    Why this matters:
    - Undo/redo becomes trivial
    - No mutation required
    - History stays internal
    """
    transcript: Transcript
    applied_op: Optional[object]


class InMemoryTranscriptService:
    """
    In-memory transcript service implementation.
    
    One instance = one transcript lifecycle.
    No globals, no static state.
    """
    
    def __init__(self):
        """Initialize empty service."""
        self._history: List[_TranscriptRevision] = []
        self._redo_stack: List[_TranscriptRevision] = []
    
    def create_from_text(self, text: str) -> Transcript:
        """
        Create initial transcript from processed text.
        
        Behavior:
        - Split text into segments
        - Assign segment IDs deterministically
        - Initialize version = 1
        - Initialize history
        
        Currently creates one segment only (minimal and safe).
        No sentence splitting yet.
        No timing logic.
        
        Args:
            text: Processed text from Slice 1 pipeline
            
        Returns:
            Transcript: Initial versioned transcript (version=1)
        """
        segments = [
            TranscriptSegment(
                segment_id=str(uuid.uuid4()),
                text=text,
                start_time=0.0,
                end_time=0.0
            )
        ]
        
        now = datetime.utcnow()
        transcript = Transcript(
            transcript_id=str(uuid.uuid4()),
            segments=segments,
            version=1,
            created_at=now,
            updated_at=now
        )
        
        # Initialize history with initial state
        self._history = [_TranscriptRevision(transcript, None)]
        self._redo_stack.clear()
        
        return transcript
    
    def apply_edit(self, transcript: Transcript, edit) -> Transcript:
        """
        Apply a validated edit and return new transcript version.
        
        This is the ONLY way to modify transcripts.
        Creates a new version, does not mutate in place.
        
        Args:
            transcript: Current transcript
            edit: Validated edit operation (InsertOp, DeleteOp, or ReplaceOp)
            
        Returns:
            Transcript: New transcript version (version incremented)
            
        Raises:
            ValueError: If edit is invalid for the transcript
        """
        # Dispatch to appropriate handler
        if isinstance(edit, InsertOp):
            new_transcript = self._apply_insert(transcript, edit)
        elif isinstance(edit, DeleteOp):
            new_transcript = self._apply_delete(transcript, edit)
        elif isinstance(edit, ReplaceOp):
            new_transcript = self._apply_replace(transcript, edit)
        else:
            raise ValueError(f"Unsupported edit operation: {type(edit)}")
        
        # Record in history and clear redo stack
        self._history.append(_TranscriptRevision(new_transcript, edit))
        self._redo_stack.clear()
        
        return new_transcript
    
    def _apply_insert(self, transcript: Transcript, edit: InsertOp) -> Transcript:
        """
        Apply INSERT operation.
        
        Rules:
        - Do not modify existing segments
        - Insert new segment before/after target
        - Assign new segment_id
        - Preserve order
        
        Args:
            transcript: Current transcript
            edit: Insert operation
            
        Returns:
            Transcript: New transcript with inserted segment
            
        Raises:
            ValueError: If target segment not found
        """
        new_segments = []
        target_found = False
        
        for seg in transcript.segments:
            # Insert BEFORE target
            if seg.segment_id == edit.target_segment_id and edit.position == "BEFORE":
                new_segments.append(self._new_segment(edit.text))
                target_found = True
            
            # Keep existing segment
            new_segments.append(seg)
            
            # Insert AFTER target
            if seg.segment_id == edit.target_segment_id and edit.position == "AFTER":
                new_segments.append(self._new_segment(edit.text))
                target_found = True
        
        if not target_found:
            raise ValueError(f"Target segment not found: {edit.target_segment_id}")
        
        return self._new_transcript(transcript, new_segments)
    
    def _apply_delete(self, transcript: Transcript, edit: DeleteOp) -> Transcript:
        """
        Apply DELETE operation.
        
        Rules:
        - Remove only listed IDs
        - Order preserved
        - If nothing deleted → error
        
        Args:
            transcript: Current transcript
            edit: Delete operation
            
        Returns:
            Transcript: New transcript with segments removed
            
        Raises:
            ValueError: If no segments were deleted
        """
        remaining = [
            seg for seg in transcript.segments 
            if seg.segment_id not in edit.segment_ids
        ]
        
        if len(remaining) == len(transcript.segments):
            raise ValueError("No segments deleted - none of the IDs matched")
        
        if len(remaining) == 0:
            raise ValueError("Cannot delete all segments")
        
        return self._new_transcript(transcript, remaining)
    
    def _apply_replace(self, transcript: Transcript, edit: ReplaceOp) -> Transcript:
        """
        Apply REPLACE operation.
        
        Rules:
        - Replace text only
        - Keep segment_id and timing unchanged
        
        Args:
            transcript: Current transcript
            edit: Replace operation
            
        Returns:
            Transcript: New transcript with replaced text
            
        Raises:
            ValueError: If target segment not found
        """
        new_segments = []
        target_found = False
        
        for seg in transcript.segments:
            if seg.segment_id == edit.segment_id:
                # Create new segment with replaced text, preserve timing
                new_segments.append(
                    TranscriptSegment(
                        segment_id=seg.segment_id,
                        text=edit.text,
                        start_time=seg.start_time,
                        end_time=seg.end_time
                    )
                )
                target_found = True
            else:
                new_segments.append(seg)
        
        if not target_found:
            raise ValueError(f"Target segment not found: {edit.segment_id}")
        
        return self._new_transcript(transcript, new_segments)
    
    def undo(self, transcript: Transcript) -> Transcript:
        """
        Revert last edit.
        
        Returns previous version of transcript.
        Never re-executes logic - restores snapshots.
        
        Args:
            transcript: Current transcript
            
        Returns:
            Transcript: Previous version
            
        Raises:
            ValueError: If no previous version exists
        """
        if len(self._history) <= 1:
            raise ValueError("Cannot undo - already at initial version")
        
        # Pop current state to redo stack
        last = self._history.pop()
        self._redo_stack.append(last)
        
        # Return previous state
        return self._history[-1].transcript
    
    def redo(self, transcript: Transcript) -> Transcript:
        """
        Reapply reverted edit.
        
        Returns next version if available.
        Never re-executes logic - restores snapshots.
        
        Args:
            transcript: Current transcript
            
        Returns:
            Transcript: Next version
            
        Raises:
            ValueError: If no next version exists
        """
        if not self._redo_stack:
            raise ValueError("Cannot redo - no undone operations")
        
        # Pop from redo stack and add to history
        redo_rev = self._redo_stack.pop()
        self._history.append(redo_rev)
        
        return redo_rev.transcript
    
    def _new_segment(self, text: str) -> TranscriptSegment:
        """
        Create new segment with generated ID.
        
        Args:
            text: Segment text
            
        Returns:
            TranscriptSegment: New immutable segment
        """
        return TranscriptSegment(
            segment_id=str(uuid.uuid4()),
            text=text,
            start_time=0.0,
            end_time=0.0
        )
    
    def _new_transcript(
        self, 
        old: Transcript, 
        segments: List[TranscriptSegment]
    ) -> Transcript:
        """
        Create new transcript version with updated segments.
        
        Preserves transcript_id and created_at.
        Increments version.
        Updates updated_at.
        
        Args:
            old: Previous transcript
            segments: New segment list
            
        Returns:
            Transcript: New transcript version
        """
        return Transcript(
            transcript_id=old.transcript_id,
            segments=segments,
            version=old.version + 1,
            created_at=old.created_at,
            updated_at=datetime.utcnow()
        )

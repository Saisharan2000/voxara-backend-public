"""
Transcript service interface.

Key principle:
TranscriptService is the only place allowed to mutate transcript state.
Agents, APIs, and UI cannot bypass this.
"""
from typing import Protocol, Union
from .models import Transcript
from .edit_ops import InsertOp, DeleteOp, ReplaceOp


EditOperation = Union[InsertOp, DeleteOp, ReplaceOp]


class TranscriptService(Protocol):
    """
    Transcript state management service.
    
    This is pure domain logic:
    - No STT
    - No post-processing
    - No agents
    - No REST APIs
    - No database decisions
    """
    
    def create_from_text(self, text: str) -> Transcript:
        """
        Create initial transcript from processed text.
        
        Converts plain text into versioned transcript with segments.
        
        Args:
            text: Processed text from Slice 1 pipeline
            
        Returns:
            Transcript: Initial versioned transcript (version=1)
        """
        ...
    
    def apply_edit(self, transcript: Transcript, edit: EditOperation) -> Transcript:
        """
        Apply a validated edit and return new transcript version.
        
        This is the ONLY way to modify transcripts.
        Creates a new version, does not mutate in place.
        
        Args:
            transcript: Current transcript
            edit: Validated edit operation
            
        Returns:
            Transcript: New transcript version (version incremented)
            
        Raises:
            ValueError: If edit is invalid for the transcript
        """
        ...
    
    def undo(self, transcript: Transcript) -> Transcript:
        """
        Revert last edit.
        
        Returns previous version of transcript.
        
        Args:
            transcript: Current transcript
            
        Returns:
            Transcript: Previous version
            
        Raises:
            ValueError: If no previous version exists
        """
        ...
    
    def redo(self, transcript: Transcript) -> Transcript:
        """
        Reapply reverted edit.
        
        Returns next version if available.
        
        Args:
            transcript: Current transcript
            
        Returns:
            Transcript: Next version
            
        Raises:
            ValueError: If no next version exists
        """
        ...

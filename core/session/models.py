"""Session state models.

This module defines the immutable SessionState model that represents
a snapshot of session state at a point in time.

Design principles:
- Immutable (frozen dataclass)
- Snapshot semantics (point-in-time view)
- No service objects stored
- No circular references
- Safe to return to callers
"""

from dataclasses import dataclass
from typing import Optional

from core.transcript.models import Transcript


@dataclass(frozen=True)
class SessionState:
    """Immutable snapshot of session state.
    
    This is a value object - it represents state at a point in time.
    It does NOT contain service objects or mutable references.
    
    Lifecycle states:
    - Created: SessionState(id, transcript=None, is_active=True)
    - After dictation: SessionState(id, transcript=Transcript(...), is_active=True)
    - After edit: SessionState(id, transcript=Transcript(v+1, ...), is_active=True)
    - After close: SessionState(id, transcript=final, is_active=False)
    
    Attributes:
        session_id: Unique identifier for this session
        transcript: Current transcript (None until first dictation)
        is_active: False after close_session() - indicates immutable state
    """
    
    session_id: str
    transcript: Optional[Transcript]
    is_active: bool
    
    def __post_init__(self):
        """Validate session state invariants."""
        if not self.session_id:
            raise ValueError("session_id cannot be empty")
        
        if not isinstance(self.is_active, bool):
            raise TypeError("is_active must be a boolean")
        
        if self.transcript is not None and not isinstance(self.transcript, Transcript):
            raise TypeError("transcript must be a Transcript instance or None")

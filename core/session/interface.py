"""Session manager interface.

This module defines the SessionManager protocol - the single authority
on session state and lifecycle.

All session operations must go through this interface. No direct access
to session state is permitted.
"""

from typing import Protocol

from core.session.models import SessionState
from core.transcript.models import Transcript
from core.transcript.service import InMemoryTranscriptService


class SessionManager(Protocol):
    """Authority on session state and lifecycle.
    
    This is the ONLY interface through which session state can be accessed
    or modified. All session operations must go through this interface.
    
    Design principles:
    - Single source of truth for session state
    - Returns immutable snapshots (never internal state)
    - Explicit error conditions
    - Clear lifecycle transitions
    - No hidden state, no globals
    """
    
    def create_session(self) -> SessionState:
        """Create a new session with no transcript.
        
        Returns:
            SessionState with:
            - session_id: Generated unique ID
            - transcript: None (no dictation yet)
            - is_active: True
        
        Guarantees:
            - Session ID is unique across all sessions
            - Session is immediately active
            - No transcript exists yet
            - Each session gets its own TranscriptService instance
        
        Raises:
            No exceptions - always succeeds
        """
        ...
    
    def close_session(self, session_id: str) -> None:
        """Close a session, making it immutable forever.
        
        Args:
            session_id: The session to close
        
        Effects:
            - Session becomes inactive (is_active=False)
            - All future write operations on this session are rejected
            - Transcript is frozen at current version
            - Read operations (get_state) still allowed
        
        Raises:
            SessionNotFoundError: If session does not exist
            SessionAlreadyClosedError: If session is already closed
        
        Note:
            Closed ≠ deleted. Closed sessions can be archived later.
        """
        ...
    
    def get_state(self, session_id: str) -> SessionState:
        """Get immutable snapshot of current session state.
        
        Args:
            session_id: The session to query
        
        Returns:
            SessionState - immutable snapshot (safe to share)
        
        Raises:
            SessionNotFoundError: If session does not exist
        
        Guarantees:
            - Returns immutable snapshot (safe to share with callers)
            - Snapshot is point-in-time (may be stale if concurrent ops)
            - Never returns internal mutable state
            - Works even on closed sessions (returns is_active=False)
        
        Concurrency:
            - Safe to call during write operations
            - May return slightly stale state
            - Always returns consistent snapshot
        """
        ...
    
    def get_transcript_service(self, session_id: str) -> InMemoryTranscriptService:
        """Get the TranscriptService for this session.
        
        Args:
            session_id: The session to query
        
        Returns:
            TranscriptService instance owned by this session
        
        Raises:
            SessionNotFoundError: If session does not exist
            SessionClosedError: If session is closed
        
        Guarantees:
            - Returns session-specific service instance
            - Service is isolated (no cross-session access)
            - Service operates on session's transcript only
            - Each session has unique service instance (never shared)
        
        Note:
            This is the ONLY way to get a TranscriptService.
            No global service access is permitted.
        """
        ...
    
    def update_transcript(
        self,
        session_id: str,
        transcript: Transcript
    ) -> None:
        """Update session's transcript (called after successful edits).
        
        This is typically called after ExecutionOrchestrator returns
        ExecutionSuccess(new_transcript). The orchestrator decides
        WHETHER the update is allowed; the manager decides WHEN it occurs.
        
        Args:
            session_id: The session to update
            transcript: New transcript version (must have higher version number)
        
        Effects:
            - Session's transcript is replaced with new version
            - Version must be higher than current version
            - Update is atomic
        
        Raises:
            SessionNotFoundError: If session does not exist
            SessionClosedError: If session is closed
            InvalidVersionError: If version is not monotonically increasing
            ConcurrentOperationError: If another operation is in progress
        
        Guarantees:
            - Transcript updates are atomic
            - No concurrent updates (enforced by concurrency policies)
            - Old transcript is never modified (immutability)
            - Version numbers are strictly increasing
        
        Concurrency:
            - Only one update at a time per session
            - Concurrent updates → second rejected immediately
            - No queuing, no retries
        """
        ...


# Custom exceptions for session operations


class SessionNotFoundError(Exception):
    """Raised when session does not exist."""
    pass


class SessionClosedError(Exception):
    """Raised when operation attempted on closed session."""
    pass


class SessionAlreadyClosedError(Exception):
    """Raised when attempting to close an already closed session."""
    pass


class InvalidVersionError(Exception):
    """Raised when transcript version is not monotonically increasing."""
    pass


class ConcurrentOperationError(Exception):
    """Raised when concurrent operation attempted on same session."""
    pass

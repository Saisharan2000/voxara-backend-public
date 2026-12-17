"""In-memory session manager implementation.

This module provides the InMemorySessionManager - a safe, deterministic
implementation of session and state management.

Design principles:
- One session = one isolated world
- Single writer per session (enforced by locks)
- Immutable snapshots (never leak internal state)
- No auto-creation, no persistence
- Each session owns its own TranscriptService instance
- Closed sessions are immutable forever
"""

import uuid
from threading import Lock
from typing import Dict, Optional

from core.session.models import SessionState
from core.session.interface import (
    SessionNotFoundError,
    SessionClosedError,
    SessionAlreadyClosedError,
    InvalidVersionError,
    ConcurrentOperationError,
)
from core.transcript.service import InMemoryTranscriptService
from core.transcript.models import Transcript


class _SessionRecord:
    """Private internal session record.
    
    This is mutable and never exposed outside the manager.
    Contains the actual session state and resources.
    
    Each session record owns:
    - Unique session ID
    - Optional transcript (None until first dictation)
    - Dedicated TranscriptService instance (never shared)
    - Active flag (becomes False on close)
    - Lock for single-writer enforcement
    """
    
    def __init__(self, session_id: str):
        self.session_id = session_id
        self.transcript: Optional[Transcript] = None
        self.transcript_service = InMemoryTranscriptService()
        self.is_active = True
        self.lock = Lock()
        self._operation_in_progress = False


class InMemorySessionManager:
    """In-memory implementation of SessionManager.
    
    This is a safe, deterministic session manager that:
    - Stores all state in memory (no persistence)
    - Enforces session isolation (no cross-session access)
    - Enforces single writer per session
    - Returns immutable snapshots
    - Never auto-creates sessions or transcripts
    
    Thread safety:
    - Global lock for session creation/deletion
    - Per-session lock for transcript updates
    - Lock-free reads (returns immutable snapshots)
    
    Lifecycle:
    - create_session() → active session with no transcript
    - (operations...)
    - close_session() → inactive session (immutable forever)
    """
    
    def __init__(self):
        """Initialize empty session manager.
        
        No sessions exist initially. Sessions must be explicitly created.
        """
        self._sessions: Dict[str, _SessionRecord] = {}
        self._global_lock = Lock()
    
    def create_session(self) -> SessionState:
        """Create a new session with no transcript.
        
        Returns:
            SessionState with:
            - session_id: Generated unique UUID
            - transcript: None (no dictation yet)
            - is_active: True
        
        Guarantees:
            - Session ID is unique across all sessions
            - Session is immediately active
            - No transcript exists yet
            - Session gets dedicated TranscriptService instance
        
        Thread safety:
            - Uses global lock for session creation
            - Safe to call concurrently from multiple threads
        """
        session_id = str(uuid.uuid4())
        
        with self._global_lock:
            record = _SessionRecord(session_id)
            self._sessions[session_id] = record
        
        return SessionState(
            session_id=session_id,
            transcript=None,
            is_active=True
        )
    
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
            Closed ≠ deleted. Closed sessions remain in memory
            and can be queried with get_state().
        """
        record = self._get_record(session_id)
        
        with record.lock:
            if not record.is_active:
                raise SessionAlreadyClosedError(
                    f"Session {session_id} is already closed"
                )
            record.is_active = False
    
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
        
        Thread safety:
            - Lock-free (no blocking)
            - Safe to call during write operations
            - Returns consistent snapshot
        """
        record = self._get_record(session_id)
        
        # Return immutable snapshot (do NOT return internal state)
        return SessionState(
            session_id=record.session_id,
            transcript=record.transcript,
            is_active=record.is_active
        )
    
    def get_transcript_service(self, session_id: str) -> InMemoryTranscriptService:
        """Get the TranscriptService for this session.
        
        Args:
            session_id: The session to query
        
        Returns:
            TranscriptService instance owned by this session
            (same instance for lifetime of session)
        
        Raises:
            SessionNotFoundError: If session does not exist
            SessionClosedError: If session is closed
        
        Guarantees:
            - Returns session-specific service instance
            - Service is isolated (no cross-session access)
            - Same instance returned for lifetime of session
            - Service operates on session's transcript only
        
        Important:
            Do not recreate services per call - always return
            the same instance for a given session.
        """
        record = self._get_record(session_id)
        
        if not record.is_active:
            raise SessionClosedError(
                f"Cannot get service for closed session {session_id}"
            )
        
        # Always return the same instance (never recreate)
        return record.transcript_service
    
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
            - No concurrent updates (enforced by per-session lock)
            - Old transcript is never modified (immutability)
            - Version numbers are strictly increasing
        
        Thread safety:
            - Uses per-session lock (single writer)
            - Concurrent updates on same session → second rejected
            - Concurrent updates on different sessions → both allowed
        """
        record = self._get_record(session_id)
        
        if not record.is_active:
            raise SessionClosedError(
                f"Cannot update transcript for closed session {session_id}"
            )
        
        # Acquire session lock (enforces single writer)
        lock_acquired = record.lock.acquire(blocking=False)
        if not lock_acquired:
            raise ConcurrentOperationError(
                f"Concurrent operation in progress for session {session_id}"
            )
        
        try:
            # Check if an operation is already in progress
            if record._operation_in_progress:
                raise ConcurrentOperationError(
                    f"Operation already in progress for session {session_id}"
                )
            
            # Mark operation in progress
            record._operation_in_progress = True
            
            try:
                # Enforce version monotonicity
                if record.transcript is not None:
                    if transcript.version <= record.transcript.version:
                        raise InvalidVersionError(
                            f"Transcript version must increase. "
                            f"Current: {record.transcript.version}, "
                            f"New: {transcript.version}"
                        )
                
                # Update transcript (atomic)
                record.transcript = transcript
            finally:
                # Clear operation flag
                record._operation_in_progress = False
        finally:
            # Release lock
            record.lock.release()
    
    def _get_record(self, session_id: str) -> _SessionRecord:
        """Get internal session record by ID.
        
        Args:
            session_id: The session to retrieve
        
        Returns:
            _SessionRecord (internal, mutable)
        
        Raises:
            SessionNotFoundError: If session does not exist
        
        Note:
            This is a private helper. Never expose this to callers.
            Do NOT auto-create sessions.
        """
        try:
            return self._sessions[session_id]
        except KeyError:
            raise SessionNotFoundError(
                f"Session {session_id} not found"
            )

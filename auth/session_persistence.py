"""
Session persistence adapter.

This module provides persistence for sessions WITHOUT modifying the frozen
Slice 6 (InMemorySessionManager). It wraps the frozen manager and syncs
state to Supabase.

Design:
- Wraps InMemorySessionManager (frozen, cannot modify)
- Extends create_session to require user_id
- Syncs session lifecycle to database
- Maintains user_id → session_id mapping
"""

from typing import Optional
from core.session.interface import SessionManager
from core.session.manager import InMemorySessionManager
from core.session.models import SessionState
from core.transcript.service import InMemoryTranscriptService
from auth.client import get_supabase_admin


class PersistentSessionManager:
    """
    Session manager with database persistence.
    
    Wraps the frozen InMemorySessionManager and adds:
    - User ownership tracking
    - Database persistence
    - User-scoped queries
    
    Note: Does NOT modify frozen Slice 6 code.
    """
    
    def __init__(self):
        """Initialize with wrapped in-memory manager."""
        self._manager = InMemorySessionManager()
        self._supabase = get_supabase_admin()
        # Map session_id → user_id (in-memory, for auth checks)
        self._session_owners: dict[str, str] = {}
    
    def create_session(self, user_id: str) -> SessionState:
        """
        Create a new session owned by user.
        
        Args:
            user_id: UUID of the owning user (from auth.users)
        
        Returns:
            SessionState from frozen manager
        
        Effects:
            - Creates session via frozen manager
            - Records ownership in database
            - Tracks user_id → session_id mapping
        
        Raises:
            Exception: If database persistence fails
        """
        # Create session via frozen manager (no user_id parameter)
        state = self._manager.create_session()
        
        # Record ownership in memory (keyed by auth user UUID)
        self._session_owners[state.session_id] = user_id
        
        # Resolve auth UUID → internal public.users.id (FK requirement)
        try:
            user_record = self._supabase.table("users").select("id").eq(
                "supabase_user_id", user_id
            ).maybe_single().execute()
            # supabase-py 2.x maybe_single().execute() returns None when no row found
            if user_record is None or not user_record.data:
                raise Exception(f"No public.users record for auth user {user_id}")
            internal_user_id = user_record.data["id"]
        except Exception as e:
            self._session_owners.pop(state.session_id, None)
            raise Exception(f"Failed to resolve user: {e}")
        
        # Persist to database
        try:
            self._supabase.table("sessions").insert({
                "id": state.session_id,
                "user_id": internal_user_id,
                "status": "active",
            }).execute()
        except Exception as e:
            # Rollback in-memory state if DB fails
            self._session_owners.pop(state.session_id, None)
            raise Exception(f"Failed to persist session: {e}")
        
        return state
    
    def close_session(self, session_id: str, user_id: Optional[str] = None) -> None:
        """
        Close a session (with ownership check).
        
        Args:
            session_id: Session to close
            user_id: User requesting closure (must match owner). If None, uses
                     in-memory ownership tracking.
        
        Raises:
            PermissionError: If user doesn't own session
            SessionNotFoundError: If session doesn't exist
        """
        # Resolve user_id from in-memory tracker if not supplied
        resolved_user_id = user_id or self._session_owners.get(session_id)
        
        # Verify ownership
        if resolved_user_id and self._session_owners.get(session_id) not in (None, resolved_user_id):
            raise PermissionError(f"User {resolved_user_id} does not own session {session_id}")
        
        # Close via frozen manager
        self._manager.close_session(session_id)
        
        # Update database
        from datetime import datetime
        self._supabase.table("sessions").update({
            "status": "closed",
            "closed_at": datetime.utcnow().isoformat()
        }).eq("id", session_id).execute()
    
    def get_state(self, session_id: str, user_id: str) -> SessionState:
        """
        Get session state (with ownership check).
        
        Args:
            session_id: Session to query
            user_id: User requesting state (must match owner)
        
        Returns:
            SessionState from frozen manager
        
        Raises:
            PermissionError: If user doesn't own session
        """
        # Verify ownership
        if self._session_owners.get(session_id) != user_id:
            raise PermissionError(f"User {user_id} does not own session {session_id}")
        
        return self._manager.get_state(session_id)
    
    def get_transcript_service(
        self, session_id: str, user_id: str
    ) -> InMemoryTranscriptService:
        """
        Get transcript service for session (with ownership check).
        
        Args:
            session_id: Session to query
            user_id: User requesting service (must match owner)
        
        Returns:
            InMemoryTranscriptService from frozen manager
        
        Raises:
            PermissionError: If user doesn't own session
        """
        # Verify ownership
        if self._session_owners.get(session_id) != user_id:
            raise PermissionError(f"User {user_id} does not own session {session_id}")
        
        return self._manager.get_transcript_service(session_id)
    
    def list_user_sessions(
        self, user_id: str, include_closed: bool = False
    ) -> list[dict]:
        """
        List all sessions owned by user.
        
        Args:
            user_id: User to query
            include_closed: Whether to include closed sessions
        
        Returns:
            List of session records from database
        """
        query = self._supabase.table("sessions").select("*").eq("user_id", user_id)
        
        if not include_closed:
            query = query.eq("status", "active")
        
        response = query.order("started_at", desc=True).execute()
        return response.data or []
    
    def update_active_transcript(
        self, session_id: str, user_id: str, transcript_id: Optional[str]
    ) -> None:
        """
        Update the active transcript for a session.
        
        Args:
            session_id: Session to update
            user_id: User requesting update (must match owner)
            transcript_id: New transcript ID (or None)
        
        Raises:
            PermissionError: If user doesn't own session
        """
        # Verify ownership
        if self._session_owners.get(session_id) != user_id:
            raise PermissionError(f"User {user_id} does not own session {session_id}")
        
        # Update database only (frozen manager doesn't track this)
        self._supabase.table("sessions").update({
            "transcript_id": transcript_id
        }).eq("id", session_id).execute()
    
    def update_transcript(self, session_id: str, transcript) -> None:
        """
        Update session transcript via the internal frozen manager.

        Used by streaming adapters (which go through PersistentSessionManager,
        not the global InMemorySessionManager singleton) to keep transcript
        state consistent within the same manager instance that was used to
        create the session.

        Args:
            session_id: Session to update
            transcript: New transcript version
        """
        self._manager.update_transcript(session_id, transcript)

    def get_session_owner(self, session_id: str) -> Optional[str]:
        """
        Get the user_id that owns a session.
        
        Args:
            session_id: Session to query
        
        Returns:
            user_id string, or None if session not found
        """
        return self._session_owners.get(session_id)

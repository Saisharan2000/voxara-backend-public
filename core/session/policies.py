"""Session concurrency and safety policies.

This module defines the explicit concurrency rules and safety policies
that govern session operations.

Design principles:
- Explicit is better than implicit
- Fail-fast on policy violations
- No hidden locks or state
- Clear reasoning for each rule
"""

from typing import Dict, Set


class ConcurrencyPolicies:
    """Concurrency and safety policies for session operations.
    
    These policies are LOCKED and must be enforced by the SessionManager
    implementation. They prevent:
    - Race conditions during edits
    - Cross-session contamination
    - Concurrent modification bugs
    - Operations on closed sessions
    """
    
    # Rule A: Single Writer Per Session
    # ----------------------------------
    # Only one edit execution at a time per session.
    #
    # Enforcement:
    #   - Lock per session (not global lock)
    #   - Concurrent requests → second rejected immediately
    #   - No queuing, no retries
    #   - Caller must handle rejection
    #
    # Rationale:
    #   - Prevents race conditions during edits
    #   - Ensures transcript version consistency
    #   - Avoids complex queuing logic
    
    @staticmethod
    def can_execute_operation(
        session_id: str,
        operations_in_progress: Set[str]
    ) -> bool:
        """Check if session can execute an operation.
        
        Args:
            session_id: The session requesting operation
            operations_in_progress: Set of session IDs with active operations
        
        Returns:
            False if:
            - Another operation is in progress for this session
            True otherwise
        
        Note:
            Session existence and closure checks are separate.
            This only checks concurrency.
        """
        return session_id not in operations_in_progress
    
    # Rule B: Read Allowed Concurrently
    # ----------------------------------
    # Multiple reads OK, even during writes.
    #
    # Guarantees:
    #   - Reads never block
    #   - Reads return consistent snapshots
    #   - Reads never see partial updates
    #
    # Implementation:
    #   - get_state() returns immutable snapshot
    #   - Snapshot may be slightly stale
    #   - Always consistent (no torn reads)
    
    @staticmethod
    def can_read_state(session_id: str) -> bool:
        """Check if session state can be read.
        
        Args:
            session_id: The session to read
        
        Returns:
            Always True - reads never blocked by writes
        
        Note:
            Returns True even during write operations.
            Caller gets immutable snapshot (may be stale).
        """
        return True
    
    # Rule C: No Cross-Session Access
    # --------------------------------
    # Session A cannot see Session B's data.
    #
    # Enforcement:
    #   - Session ID required for all operations
    #   - No global transcript access
    #   - No shared service instances
    #   - No cross-session queries
    #
    # Rationale:
    #   - Prevents "User A edited User B's notes"
    #   - Ensures session isolation
    #   - Simplifies security model
    
    @staticmethod
    def validate_session_access(
        requested_session_id: str,
        accessor_session_id: str
    ) -> bool:
        """Validate session can only access itself.
        
        Args:
            requested_session_id: The session being accessed
            accessor_session_id: The session requesting access
        
        Returns:
            True if session IDs match, False otherwise
        
        Note:
            Future: This will be expanded for multi-user scenarios
            where authorization rules may allow cross-session access
            (e.g., shared notes, admin access).
            
            For now: strict isolation, no exceptions.
        """
        return requested_session_id == accessor_session_id
    
    # Rule D: Closed Sessions Are Immutable
    # --------------------------------------
    # Any write operation on closed session → rejected.
    #
    # Effects:
    #   - update_transcript() → SessionClosedError
    #   - get_transcript_service() → SessionClosedError
    #   - get_state() → Returns state with is_active=False (allowed)
    #
    # Rationale:
    #   - Closed sessions are immutable forever
    #   - Prevents "undo broke someone else's transcript"
    #   - Clear lifecycle (create → active → closed)
    
    @staticmethod
    def validate_session_active(
        is_active: bool,
        operation: str
    ) -> bool:
        """Check if session is active for given operation.
        
        Args:
            is_active: Current session active state
            operation: Operation being attempted ("read" | "write")
        
        Returns:
            True if operation is allowed, False otherwise
        
        Operation rules:
            - "read": Always allowed (even on closed sessions)
            - "write": Allowed only on active sessions
        """
        if operation == "read":
            return True
        elif operation == "write":
            return is_active
        else:
            raise ValueError(f"Unknown operation: {operation}")
    
    # Transcript Version Monotonicity
    # --------------------------------
    # Transcript versions must be strictly increasing.
    #
    # Enforcement:
    #   - update_transcript() checks: new_version > current_version
    #   - Equal versions → rejected
    #   - Lower versions → rejected
    #
    # Rationale:
    #   - Prevents accidental overwrites
    #   - Detects concurrent modification bugs
    #   - Ensures version consistency
    
    @staticmethod
    def validate_version_monotonic(
        current_version: int,
        new_version: int
    ) -> bool:
        """Check if new version is strictly greater than current.
        
        Args:
            current_version: Current transcript version (or 0 if None)
            new_version: New transcript version
        
        Returns:
            True if new_version > current_version, False otherwise
        
        Note:
            Current version 0 means no transcript yet.
            First transcript must be version 0 or higher.
        """
        return new_version > current_version


# Policy documentation for implementation reference

POLICY_RULES = """
SLICE 6 CONCURRENCY POLICIES (LOCKED)
======================================

Rule A: Single Writer Per Session
----------------------------------
- Only one edit execution at a time per session
- Lock per session (not global)
- Concurrent requests → second rejected immediately
- No queuing, no retries

Rule B: Read Allowed Concurrently
----------------------------------
- Multiple reads OK, even during writes
- Reads return immutable snapshots
- Reads never see partial updates
- Snapshots may be slightly stale

Rule C: No Cross-Session Access
--------------------------------
- Session A cannot see Session B's data
- Session ID required for all operations
- No global transcript access
- No shared service instances

Rule D: Closed Sessions Are Immutable
--------------------------------------
- Write operations → SessionClosedError
- Read operations → Allowed (returns is_active=False)
- Transcript frozen at close time
- Immutable forever

Transcript Version Monotonicity
--------------------------------
- Versions must be strictly increasing
- Equal versions → rejected
- Lower versions → rejected
- Detects concurrent modification bugs
"""

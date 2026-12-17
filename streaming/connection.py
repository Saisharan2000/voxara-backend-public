"""
Connection state model for Slice 8.

PURE STATE MODEL. No WebSocket. No async. No transcript storage.
"""

from enum import Enum
from dataclasses import dataclass
from streaming.audio_buffer import AudioBuffer


class ConnectionState(str, Enum):
    """
    WebSocket connection states (MONOTONIC PROGRESSION).
    
    State transitions are unidirectional:
    CONNECTING → ACTIVE → CLOSING → CLOSED
    
    No reopening. No backwards transitions.
    """
    CONNECTING = "CONNECTING"
    ACTIVE = "ACTIVE"
    CLOSING = "CLOSING"
    CLOSED = "CLOSED"


@dataclass(frozen=True)
class ConnectionContext:
    """
    Connection state container.
    
    One connection = one session (immutable binding).
    
    Frozen design rationale:
    - connection_id: immutable (identity)
    - session_id: immutable (explicit constraint)
    - state: immutable (transitions via new instance)
    - audio_buffer: mutable reference (buffer mutates internally)
    
    State transitions create new ConnectionContext instances.
    """
    connection_id: str
    session_id: str
    state: ConnectionState
    audio_buffer: AudioBuffer
    
    def can_accept_messages(self) -> bool:
        """
        Check if connection can accept messages.
        
        Returns:
            True if state is ACTIVE
        """
        return self.state == ConnectionState.ACTIVE
    
    def is_closed(self) -> bool:
        """
        Check if connection is closed.
        
        Returns:
            True if state is CLOSED
        """
        return self.state == ConnectionState.CLOSED
    
    def is_closing_or_closed(self) -> bool:
        """
        Check if connection is closing or closed.
        
        Returns:
            True if state is CLOSING or CLOSED
        """
        return self.state in (ConnectionState.CLOSING, ConnectionState.CLOSED)
    
    def transition_to(self, new_state: ConnectionState) -> "ConnectionContext":
        """
        Create new ConnectionContext with transitioned state.
        
        Validates monotonic progression:
        CONNECTING → ACTIVE → CLOSING → CLOSED
        
        Args:
            new_state: Target state
            
        Returns:
            New ConnectionContext with updated state
            
        Raises:
            ValueError: If transition is invalid
        """
        # Define valid transitions
        valid_transitions = {
            ConnectionState.CONNECTING: {ConnectionState.ACTIVE, ConnectionState.CLOSED},
            ConnectionState.ACTIVE: {ConnectionState.CLOSING, ConnectionState.CLOSED},
            ConnectionState.CLOSING: {ConnectionState.CLOSED},
            ConnectionState.CLOSED: set(),  # Terminal state
        }
        
        if new_state not in valid_transitions.get(self.state, set()):
            raise ValueError(
                f"Invalid state transition: {self.state.value} → {new_state.value}"
            )
        
        # Create new instance with updated state
        return ConnectionContext(
            connection_id=self.connection_id,
            session_id=self.session_id,
            state=new_state,
            audio_buffer=self.audio_buffer
        )

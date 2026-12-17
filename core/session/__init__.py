"""Session and state management (Slice 6).

This package provides session-scoped ownership and lifecycle management
for transcripts and transcript services.

Core principle: One Session = One Isolated World

Each session owns:
- Exactly one active transcript
- Exactly one TranscriptService instance
- Its own edit history
- Its own lifecycle

Public API:
    - SessionState: Immutable session snapshot
    - SessionManager: Protocol for session operations
    - ConcurrencyPolicies: Explicit concurrency rules
    
Exceptions:
    - SessionNotFoundError
    - SessionClosedError
    - SessionAlreadyClosedError
    - InvalidVersionError
    - ConcurrentOperationError
"""

from core.session.models import SessionState
from core.session.interface import (
    SessionManager,
    SessionNotFoundError,
    SessionClosedError,
    SessionAlreadyClosedError,
    InvalidVersionError,
    ConcurrentOperationError,
)
from core.session.policies import ConcurrencyPolicies

__all__ = [
    # Models
    "SessionState",
    
    # Interface
    "SessionManager",
    
    # Policies
    "ConcurrencyPolicies",
    
    # Exceptions
    "SessionNotFoundError",
    "SessionClosedError",
    "SessionAlreadyClosedError",
    "InvalidVersionError",
    "ConcurrentOperationError",
]

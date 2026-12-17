"""
Session Invalidation Jobs (Protocol-Based Contracts).

Responsibilities:
- Kill active sessions after state changes
- Evict WebSocket connections
- Invalidate cached entitlements
- Force re-authentication

FROZEN DESIGN: See SLICE11_STEP5_DESIGN.md
Trigger: On state change (event-driven)

NO LOGIC IMPLEMENTED YET.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional, Protocol
from uuid import UUID
from api.entitlements.models import SubscriptionState
from api.jobs.contracts import (
    ReasonCode,
    StateTransitionEvent,
    JobExecutionContext,
    JobResult,
)


@dataclass(frozen=True)
class SessionInvalidationInput:
    """Input for session invalidation."""
    user_id: UUID
    reason: str  # "downgraded", "locked", "expired", "payment_failed"
    new_state: SubscriptionState
    kill_websockets: bool
    force_logout: bool


@dataclass(frozen=True)
class SessionInvalidationResult:
    """Result of session invalidation."""
    user_id: UUID
    sessions_killed: int
    websockets_closed: int
    caches_cleared: int
    success: bool
    timestamp: datetime


@dataclass(frozen=True)
class WebSocketEvictionInput:
    """Input for WebSocket eviction."""
    user_id: UUID
    reason: str
    grace_period_seconds: int  # Allow time to receive final message


@dataclass(frozen=True)
class WebSocketEvictionResult:
    """Result of WebSocket eviction."""
    user_id: UUID
    connections_closed: int
    close_code: int  # WebSocket close code
    close_reason: str
    timestamp: datetime


@dataclass(frozen=True)
class CacheInvalidationInput:
    """Input for cache invalidation."""
    user_id: UUID
    cache_keys: List[str]  # Specific keys to invalidate


@dataclass(frozen=True)
class CacheInvalidationResult:
    """Result of cache invalidation."""
    user_id: UUID
    keys_invalidated: int
    success: bool
    timestamp: datetime


@dataclass(frozen=True)
class SessionInvalidationJobResult(JobResult):
    """Result for session invalidation job run."""
    sessions_killed: int
    websockets_closed: int
    caches_cleared: int


# ============================================================================
# JOB PROTOCOL (NO IMPLEMENTATION)
# ============================================================================


class SessionInvalidationJob(Protocol):
    """
    Protocol for session invalidation jobs.
    
    Responsibilities:
    - Kill active sessions after state changes
    - Evict WebSocket connections
    - Invalidate cached entitlements
    - Force re-authentication
    
    Trigger: Event-driven (after state mutations)
    
    Idempotency: Safe to retry. Killing killed sessions is safe.
    Failure mode: Best effort. Log failures but don't block.
    
    State mutations: NONE (read-only, only kills sessions)
    """
    
    def run(
        self,
        context: JobExecutionContext,
        user_ids: List[UUID],
    ) -> SessionInvalidationJobResult:
        """
        Execute session invalidation.
        
        Process:
        1. Kill active REST sessions (JWT blacklist)
        2. Close WebSocket connections
        3. Clear entitlement caches
        4. Emit audit events
        5. Return aggregate result
        
        Args:
            context: Job execution context (dry_run, timestamp, job_id)
            user_ids: Users whose sessions should be invalidated
            
        Returns:
            SessionInvalidationJobResult with kill counts
        """
        ...


class SessionKiller(Protocol):
    """Protocol for session killing."""
    
    def invalidate_sessions(
        self,
        invalidation_input: SessionInvalidationInput,
        dry_run: bool = False,
    ) -> SessionInvalidationResult:
        """
        Invalidate all sessions for a user.
        
        Kill active REST sessions (JWT blacklist).
        Close WebSocket connections.
        Clear entitlement caches.
        
        Use cases: Downgrade, lock, grace expiry, payment failed
        """
        ...


class WebSocketEvictor(Protocol):
    """Protocol for WebSocket eviction."""
    
    def evict_connections(
        self,
        eviction_input: WebSocketEvictionInput,
        dry_run: bool = False,
    ) -> WebSocketEvictionResult:
        """
        Forcefully close WebSocket connections.
        
        Send final ERROR message.
        Close with appropriate code (1008/4000/4001).
        Remove from connection registry.
        
        Close codes:
        - 1008: Policy violation (locked)
        - 4000: Subscription expired
        - 4001: Payment failed
        """
        ...


class EntitlementCacheClearer(Protocol):
    """Protocol for cache invalidation."""
    
    def clear_cache(
        self,
        user_id: UUID,
        dry_run: bool = False,
    ) -> CacheInvalidationResult:
        """
        Clear cached entitlement data for user.
        
        Invalidate ResolvedEntitlements cache.
        Clear plan/state cache.
        Force next request to re-resolve.
        
        Use cases: State change, plan change, abuse flag
        """
        ...


class StaleSessionMonitor(Protocol):
    """Protocol for stale session monitoring."""
    
    def monitor_stale_sessions(
        self,
        max_age_hours: int = 24,
        dry_run: bool = False,
    ) -> List[UUID]:
        """
        Find and kill stale sessions.
        
        Query sessions older than max_age.
        Check if user still has access.
        Kill sessions for locked/downgraded users.
        """
        ...

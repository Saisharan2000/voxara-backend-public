"""
Slice 11 Step 5 - Phase 4: Side Effect Execution Model (FROZEN).

Side effects are declarative, async, retryable, and isolated.

FROZEN RULES:
- Side effects are declared, not executed inline
- Two-phase execution (declare → execute)
- At-least-once delivery
- Idempotent execution
- Isolated (one failure ≠ all fail)
- Observable (emit events)
- Non-blocking
- Bounded retries
- No rollback
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import List, Dict, Any, Optional
from uuid import UUID, uuid4
import time

from api.jobs.events import EventEmitter


# =============================================================================
# Side Effect Models
# =============================================================================

@dataclass(frozen=True)
class SideEffect:
    """
    A declared side effect that needs execution.
    
    FROZEN FIELDS:
    - effect_id: UUID
    - event_id: Parent transition event
    - effect_type: What to execute
    - target: What object (user_id, session_id, etc.)
    - status: pending / success / failed
    - retries: Retry count
    - last_attempt: Timestamp
    - error: Failure reason
    - correlation_id: For tracing
    """
    effect_id: UUID
    event_id: UUID
    effect_type: str
    target: UUID
    status: str  # "pending" | "success" | "failed"
    retries: int = 0
    last_attempt: Optional[datetime] = None
    error: Optional[str] = None
    correlation_id: str = ""


# =============================================================================
# Side Effect Executors (Protocols)
# =============================================================================

class SideEffectExecutor(ABC):
    """
    Base class for all side effect executors.
    
    FROZEN RULES:
    - Must be idempotent
    - Must not mutate domain state
    - Must not modify entitlements
    - Must not change credits
    - Must not alter plans
    - Can only reflect/enforce/clean state
    """
    
    @abstractmethod
    def execute(self, user_id: UUID, metadata: Dict[str, Any]) -> None:
        """Execute the side effect."""
        pass
    
    @abstractmethod
    def can_retry(self, error: Exception) -> bool:
        """Determine if error is retryable."""
        pass


class InvalidateSessionsExecutor(SideEffectExecutor):
    """
    Invalidate all active sessions for a user.
    
    This reflects state change - does not decide policy.
    """
    
    def __init__(self, session_store: Any):
        self.session_store = session_store
    
    def execute(self, user_id: UUID, metadata: Dict[str, Any]) -> None:
        """Kill all user sessions."""
        # V1: Placeholder - will integrate with session management
        # In production, this calls session_store.invalidate_all(user_id)
        pass
    
    def can_retry(self, error: Exception) -> bool:
        """Session invalidation is always retriable."""
        return True


class EvictWebSocketsExecutor(SideEffectExecutor):
    """
    Force-disconnect all WebSocket connections for a user.
    
    This enforces state change immediately.
    """
    
    def __init__(self, websocket_manager: Any):
        self.websocket_manager = websocket_manager
    
    def execute(self, user_id: UUID, metadata: Dict[str, Any]) -> None:
        """Disconnect all user WebSockets."""
        # V1: Placeholder - will integrate with WebSocket manager
        # In production, this calls websocket_manager.disconnect_all(user_id)
        pass
    
    def can_retry(self, error: Exception) -> bool:
        """WebSocket eviction is retriable."""
        return True


class RefreshEntitlementsExecutor(SideEffectExecutor):
    """
    Refresh entitlement cache for a user.
    
    This ensures next request sees updated state.
    """
    
    def __init__(self, cache_manager: Any):
        self.cache_manager = cache_manager
    
    def execute(self, user_id: UUID, metadata: Dict[str, Any]) -> None:
        """Clear entitlement cache."""
        # V1: Placeholder - will integrate with cache
        # In production, this calls cache_manager.invalidate(f"entitlements:{user_id}")
        pass
    
    def can_retry(self, error: Exception) -> bool:
        """Cache clear is retriable."""
        return True


class ClearCacheExecutor(SideEffectExecutor):
    """
    Clear all cached data for a user.
    
    Ensures consistency after state change.
    """
    
    def __init__(self, cache_manager: Any):
        self.cache_manager = cache_manager
    
    def execute(self, user_id: UUID, metadata: Dict[str, Any]) -> None:
        """Clear user cache."""
        # V1: Placeholder
        pass
    
    def can_retry(self, error: Exception) -> bool:
        """Cache clear is always retriable."""
        return True


class RevokeAPITokensExecutor(SideEffectExecutor):
    """
    Revoke all API tokens for a locked user.
    
    Security measure for LOCKED state.
    """
    
    def __init__(self, token_store: Any):
        self.token_store = token_store
    
    def execute(self, user_id: UUID, metadata: Dict[str, Any]) -> None:
        """Revoke all tokens."""
        # V1: Placeholder
        pass
    
    def can_retry(self, error: Exception) -> bool:
        """Token revocation is retriable."""
        return True


# =============================================================================
# Side Effect Registry (FROZEN)
# =============================================================================

class SideEffectRegistry:
    """
    Registry of all side effect executors.
    
    FROZEN RULES:
    - All effects must be registered
    - No ad-hoc execution
    - Each effect has one executor
    """
    
    def __init__(
        self,
        session_store: Any = None,
        websocket_manager: Any = None,
        cache_manager: Any = None,
        token_store: Any = None,
    ):
        self._executors: Dict[str, SideEffectExecutor] = {
            "invalidate_sessions": InvalidateSessionsExecutor(session_store),
            "evict_websockets": EvictWebSocketsExecutor(websocket_manager),
            "refresh_entitlements": RefreshEntitlementsExecutor(cache_manager),
            "clear_cache": ClearCacheExecutor(cache_manager),
            "revoke_api_tokens": RevokeAPITokensExecutor(token_store),
        }
    
    def get_executor(self, effect_type: str) -> SideEffectExecutor:
        """Get executor for effect type."""
        if effect_type not in self._executors:
            raise ValueError(f"Unknown side effect type: {effect_type}")
        return self._executors[effect_type]
    
    def list_all(self) -> List[str]:
        """List all registered effect types."""
        return list(self._executors.keys())


# =============================================================================
# Side Effect Runner (Two-Phase Execution)
# =============================================================================

class SideEffectRunner:
    """
    Executes side effects with retry logic.
    
    FROZEN RULES:
    - Two-phase: declare → execute
    - At-least-once delivery
    - Idempotent execution
    - Isolated failures
    - Observable (emits events)
    - Non-blocking
    - Bounded retries (max 3)
    - No automatic rollback
    """
    
    MAX_RETRIES = 3
    
    def __init__(
        self,
        registry: SideEffectRegistry,
        event_emitter: EventEmitter,
    ):
        self.registry = registry
        self.event_emitter = event_emitter
    
    def execute_all(
        self,
        user_id: UUID,
        effect_types: List[str],
        parent_event_id: UUID,
        correlation_id: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> tuple[List[str], List[str]]:
        """
        Execute all declared side effects.
        
        Returns:
            (succeeded_effects, failed_effects)
        
        FROZEN BEHAVIOR:
        - Execute all effects regardless of individual failures
        - Retry failed effects up to MAX_RETRIES
        - Emit events for each attempt
        - Return final status
        """
        metadata = metadata or {}
        succeeded = []
        failed = []
        
        for effect_type in effect_types:
            success = self._execute_with_retry(
                user_id=user_id,
                effect_type=effect_type,
                parent_event_id=parent_event_id,
                correlation_id=correlation_id,
                metadata=metadata,
            )
            
            if success:
                succeeded.append(effect_type)
            else:
                failed.append(effect_type)
        
        # Emit partial execution event if some failed
        if failed:
            self.event_emitter.emit_partial_execution(
                user_id=user_id,
                transition_event_id=parent_event_id,
                correlation_id=correlation_id,
                succeeded_effects=succeeded,
                failed_effects=failed,
            )
        
        return succeeded, failed
    
    def _execute_with_retry(
        self,
        user_id: UUID,
        effect_type: str,
        parent_event_id: UUID,
        correlation_id: str,
        metadata: Dict[str, Any],
    ) -> bool:
        """Execute single effect with retry logic."""
        executor = self.registry.get_executor(effect_type)
        
        for attempt in range(self.MAX_RETRIES):
            try:
                # Emit start event
                self.event_emitter.emit_side_effect_started(
                    user_id=user_id,
                    effect_type=effect_type,
                    parent_event_id=parent_event_id,
                    correlation_id=correlation_id,
                )
                
                # Execute
                start_time = time.perf_counter()
                executor.execute(user_id, metadata)
                execution_time = (time.perf_counter() - start_time) * 1000
                
                # Emit success event
                self.event_emitter.emit_side_effect_succeeded(
                    user_id=user_id,
                    effect_type=effect_type,
                    parent_event_id=parent_event_id,
                    correlation_id=correlation_id,
                    execution_time_ms=execution_time,
                )
                
                return True
            
            except Exception as e:
                retryable = executor.can_retry(e)
                
                # Emit failure event
                self.event_emitter.emit_side_effect_failed(
                    user_id=user_id,
                    effect_type=effect_type,
                    parent_event_id=parent_event_id,
                    correlation_id=correlation_id,
                    error=str(e),
                    retryable=retryable,
                    retry_count=attempt,
                )
                
                if not retryable:
                    # Permanent failure - stop retrying
                    return False
                
                if attempt == self.MAX_RETRIES - 1:
                    # Max retries exceeded
                    return False
                
                # Continue to next retry
                continue
        
        return False

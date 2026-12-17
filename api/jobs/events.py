"""
Slice 11 Step 5 - Phase 3: Event Emission Infrastructure (FROZEN).

Event emission provides audit trail, replayability, and observability.

FROZEN RULES:
- Every state mutation must emit an event
- Events are immutable (append-only)
- Events are replayable
- Events are correlated
- Failures emit events
- No silent mutations
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, List, Dict, Any
from uuid import UUID, uuid4

from api.entitlements.models import SubscriptionState, PlanId
from api.jobs.contracts import ReasonCode, StateTransitionEvent


# =============================================================================
# Extended Event Types
# =============================================================================

@dataclass(frozen=True)
class TransitionApprovedEvent:
    """Emitted after validator approves but before execution."""
    event_id: UUID
    user_id: UUID
    from_state: SubscriptionState
    to_state: SubscriptionState
    reason_code: ReasonCode
    actor: str
    timestamp: datetime
    correlation_id: str
    validator_version: str = "1.0.0"


@dataclass(frozen=True)
class TransitionExecutedEvent:
    """Emitted after successful state mutation."""
    event_id: UUID
    user_id: UUID
    from_state: SubscriptionState
    to_state: SubscriptionState
    reason_code: ReasonCode
    actor: str
    timestamp: datetime
    correlation_id: str
    side_effects_required: List[str]
    execution_time_ms: float


@dataclass(frozen=True)
class ValidationRejectedEvent:
    """Emitted when validator rejects transition."""
    event_id: UUID
    user_id: UUID
    from_state: SubscriptionState
    to_state: SubscriptionState
    reason_code: ReasonCode
    actor: str
    timestamp: datetime
    correlation_id: str
    error_code: str
    error_message: str


@dataclass(frozen=True)
class SideEffectStartedEvent:
    """Emitted when side effect execution begins."""
    event_id: UUID
    user_id: UUID
    effect_type: str
    parent_event_id: UUID
    timestamp: datetime
    correlation_id: str


@dataclass(frozen=True)
class SideEffectSucceededEvent:
    """Emitted when side effect completes successfully."""
    event_id: UUID
    user_id: UUID
    effect_type: str
    parent_event_id: UUID
    timestamp: datetime
    correlation_id: str
    execution_time_ms: float


@dataclass(frozen=True)
class SideEffectFailedEvent:
    """Emitted when side effect fails."""
    event_id: UUID
    user_id: UUID
    effect_type: str
    parent_event_id: UUID
    timestamp: datetime
    correlation_id: str
    error: str
    retryable: bool
    retry_count: int


@dataclass(frozen=True)
class PartialExecutionEvent:
    """Emitted when some side effects succeed but others fail."""
    event_id: UUID
    user_id: UUID
    transition_event_id: UUID
    timestamp: datetime
    correlation_id: str
    succeeded_effects: List[str]
    failed_effects: List[str]


# =============================================================================
# Event Emitter
# =============================================================================

class EventEmitter:
    """
    Responsible for creating and storing events.
    
    FROZEN RULES:
    - Events are immutable
    - Events are append-only
    - Events must be correlated
    - Event IDs are UUIDs
    - Timestamps are UTC
    """
    
    def __init__(self, event_store: 'EventStore'):
        self.event_store = event_store
    
    def emit_transition_approved(
        self,
        user_id: UUID,
        from_state: SubscriptionState,
        to_state: SubscriptionState,
        reason_code: ReasonCode,
        actor: str,
        correlation_id: str,
    ) -> TransitionApprovedEvent:
        """Emit approval event."""
        event = TransitionApprovedEvent(
            event_id=uuid4(),
            user_id=user_id,
            from_state=from_state,
            to_state=to_state,
            reason_code=reason_code,
            actor=actor,
            timestamp=datetime.utcnow(),
            correlation_id=correlation_id,
        )
        self.event_store.append(event)
        return event
    
    def emit_transition_executed(
        self,
        user_id: UUID,
        from_state: SubscriptionState,
        to_state: SubscriptionState,
        reason_code: ReasonCode,
        actor: str,
        correlation_id: str,
        side_effects_required: List[str],
        execution_time_ms: float,
    ) -> TransitionExecutedEvent:
        """Emit execution event."""
        event = TransitionExecutedEvent(
            event_id=uuid4(),
            user_id=user_id,
            from_state=from_state,
            to_state=to_state,
            reason_code=reason_code,
            actor=actor,
            timestamp=datetime.utcnow(),
            correlation_id=correlation_id,
            side_effects_required=side_effects_required,
            execution_time_ms=execution_time_ms,
        )
        self.event_store.append(event)
        return event
    
    def emit_validation_rejected(
        self,
        user_id: UUID,
        from_state: SubscriptionState,
        to_state: SubscriptionState,
        reason_code: ReasonCode,
        actor: str,
        correlation_id: str,
        error_code: str,
        error_message: str,
    ) -> ValidationRejectedEvent:
        """Emit rejection event."""
        event = ValidationRejectedEvent(
            event_id=uuid4(),
            user_id=user_id,
            from_state=from_state,
            to_state=to_state,
            reason_code=reason_code,
            actor=actor,
            timestamp=datetime.utcnow(),
            correlation_id=correlation_id,
            error_code=error_code,
            error_message=error_message,
        )
        self.event_store.append(event)
        return event
    
    def emit_side_effect_started(
        self,
        user_id: UUID,
        effect_type: str,
        parent_event_id: UUID,
        correlation_id: str,
    ) -> SideEffectStartedEvent:
        """Emit side effect start event."""
        event = SideEffectStartedEvent(
            event_id=uuid4(),
            user_id=user_id,
            effect_type=effect_type,
            parent_event_id=parent_event_id,
            timestamp=datetime.utcnow(),
            correlation_id=correlation_id,
        )
        self.event_store.append(event)
        return event
    
    def emit_side_effect_succeeded(
        self,
        user_id: UUID,
        effect_type: str,
        parent_event_id: UUID,
        correlation_id: str,
        execution_time_ms: float,
    ) -> SideEffectSucceededEvent:
        """Emit side effect success event."""
        event = SideEffectSucceededEvent(
            event_id=uuid4(),
            user_id=user_id,
            effect_type=effect_type,
            parent_event_id=parent_event_id,
            timestamp=datetime.utcnow(),
            correlation_id=correlation_id,
            execution_time_ms=execution_time_ms,
        )
        self.event_store.append(event)
        return event
    
    def emit_side_effect_failed(
        self,
        user_id: UUID,
        effect_type: str,
        parent_event_id: UUID,
        correlation_id: str,
        error: str,
        retryable: bool,
        retry_count: int,
    ) -> SideEffectFailedEvent:
        """Emit side effect failure event."""
        event = SideEffectFailedEvent(
            event_id=uuid4(),
            user_id=user_id,
            effect_type=effect_type,
            parent_event_id=parent_event_id,
            timestamp=datetime.utcnow(),
            correlation_id=correlation_id,
            error=error,
            retryable=retryable,
            retry_count=retry_count,
        )
        self.event_store.append(event)
        return event
    
    def emit_partial_execution(
        self,
        user_id: UUID,
        transition_event_id: UUID,
        correlation_id: str,
        succeeded_effects: List[str],
        failed_effects: List[str],
    ) -> PartialExecutionEvent:
        """Emit partial execution event."""
        event = PartialExecutionEvent(
            event_id=uuid4(),
            user_id=user_id,
            transition_event_id=transition_event_id,
            timestamp=datetime.utcnow(),
            correlation_id=correlation_id,
            succeeded_effects=succeeded_effects,
            failed_effects=failed_effects,
        )
        self.event_store.append(event)
        return event


# =============================================================================
# Event Store
# =============================================================================

EventType = (
    TransitionApprovedEvent |
    TransitionExecutedEvent |
    ValidationRejectedEvent |
    SideEffectStartedEvent |
    SideEffectSucceededEvent |
    SideEffectFailedEvent |
    PartialExecutionEvent |
    StateTransitionEvent
)


class EventStore:
    """
    Append-only event storage.
    
    FROZEN RULES:
    - Events are never updated
    - Events are never deleted
    - Events are never compacted
    - Events can be queried by user_id, correlation_id, event_type
    
    This is in-memory for V1. Production will use database.
    """
    
    def __init__(self):
        self._events: List[EventType] = []
    
    def append(self, event: EventType) -> None:
        """Append event to store (idempotent)."""
        # Check for duplicate event_id
        if any(e.event_id == event.event_id for e in self._events):
            # Idempotency: already stored
            return
        
        self._events.append(event)
    
    def get_by_user(self, user_id: UUID) -> List[EventType]:
        """Get all events for a user."""
        return [e for e in self._events if e.user_id == user_id]
    
    def get_by_correlation(self, correlation_id: str) -> List[EventType]:
        """Get all events in a correlation chain."""
        return [e for e in self._events if e.correlation_id == correlation_id]
    
    def get_by_type(self, event_type: type) -> List[EventType]:
        """Get all events of a specific type."""
        return [e for e in self._events if isinstance(e, event_type)]
    
    def get_all(self) -> List[EventType]:
        """Get all events (for replay/debugging)."""
        return list(self._events)
    
    def count(self) -> int:
        """Get total event count."""
        return len(self._events)
    
    def clear(self) -> None:
        """Clear all events (TEST ONLY)."""
        self._events.clear()

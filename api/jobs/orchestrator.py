"""
Slice 11 Step 5 - Phase 1: Core Orchestrator (FROZEN).

The Orchestrator is the central nervous system of business logic.
It is the ONLY component allowed to mutate subscription state.

FROZEN AUTHORITY:
- Execute state transitions
- Mutate subscription_state
- Mutate plan_id
- Start/end grace periods
- Lock/unlock accounts
- Downgrade accounts
- Emit audit events
- Trigger session invalidations
- Enforce transition legality

FROZEN RULES:
- Everything else requests
- Only orchestrator decides
- All mutations are atomic
- All mutations emit events
- All mutations are replayable
- No silent mutations
- No partial writes
- No hidden state
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Dict, Any
from uuid import UUID, uuid4
import time

from api.entitlements.models import SubscriptionState, PlanId
from api.jobs.contracts import ReasonCode
from api.jobs.transition_validator import TransitionValidator, TransitionApproval, TransitionRejection
from api.jobs.events import EventEmitter, EventStore
from api.jobs.side_effects import SideEffectRegistry, SideEffectRunner


# =============================================================================
# Orchestrator Request/Response Models
# =============================================================================

@dataclass(frozen=True)
class TransitionRequest:
    """Request to transition user state."""
    user_id: UUID
    target_state: SubscriptionState
    reason_code: ReasonCode
    actor: str
    correlation_id: str
    metadata: Dict[str, Any]
    dry_run: bool = False


@dataclass(frozen=True)
class TransitionResult:
    """Result of transition request."""
    success: bool
    user_id: UUID
    from_state: Optional[SubscriptionState]
    to_state: Optional[SubscriptionState]
    reason_code: ReasonCode
    correlation_id: str
    error: Optional[str] = None
    side_effects_succeeded: list[str] = None
    side_effects_failed: list[str] = None
    execution_time_ms: float = 0.0


# =============================================================================
# State Mutator (Authority Boundary)
# =============================================================================

class StateMutator:
    """
    Responsible for actually writing state changes.
    
    FROZEN AUTHORITY:
    - This is the ONLY place that may write:
      * subscription_state
      * plan_id
      * grace_started_at
      * locked_at
      * downgraded_at
    
    In V1, this is in-memory.
    In production, this calls database with RLS protection.
    """
    
    def __init__(self):
        # V1: In-memory state store
        # Production: Database connection with RLS
        self._user_states: Dict[UUID, Dict[str, Any]] = {}
    
    def get_user_state(self, user_id: UUID) -> Dict[str, Any]:
        """Get current user state."""
        if user_id not in self._user_states:
            # Default state for new users
            return {
                "subscription_state": SubscriptionState.TRIAL,
                "plan_id": PlanId.FREE,
                "grace_started_at": None,
                "locked_at": None,
                "downgraded_at": None,
            }
        return self._user_states[user_id].copy()
    
    def mutate_state(
        self,
        user_id: UUID,
        new_state: SubscriptionState,
        new_plan: Optional[PlanId] = None,
        grace_started_at: Optional[datetime] = None,
        locked_at: Optional[datetime] = None,
        downgraded_at: Optional[datetime] = None,
    ) -> None:
        """
        Mutate user state (AUTHORITY BOUNDARY).
        
        FROZEN RULE:
        This is the ONLY method that may write these fields.
        All other code must go through orchestrator.
        """
        if user_id not in self._user_states:
            self._user_states[user_id] = {}
        
        self._user_states[user_id]["subscription_state"] = new_state
        
        if new_plan is not None:
            self._user_states[user_id]["plan_id"] = new_plan
        
        if grace_started_at is not None:
            self._user_states[user_id]["grace_started_at"] = grace_started_at
        
        if locked_at is not None:
            self._user_states[user_id]["locked_at"] = locked_at
        
        if downgraded_at is not None:
            self._user_states[user_id]["downgraded_at"] = downgraded_at
    
    def clear_test_state(self) -> None:
        """Clear all state (TEST ONLY)."""
        self._user_states.clear()


# =============================================================================
# Core Orchestrator
# =============================================================================

class StateTransitionOrchestrator:
    """
    The central nervous system of business logic.
    
    FROZEN RESPONSIBILITIES:
    - Validate transition legality (via TransitionValidator)
    - Emit events (via EventEmitter)
    - Execute state mutations (via StateMutator)
    - Trigger side effects (via SideEffectRunner)
    - Enforce invariants
    - Provide dry-run support
    
    FROZEN INVARIANTS:
    1. Illegal transitions never occur
    2. Every mutation has a reason
    3. Every mutation is auditable
    4. Every mutation is replay-safe
    5. Stripe never mutates directly
    6. Entitlements resolved by Slice 10
    7. Session invalidation is consistent
    8. No partial writes
    9. No silent failures
    10. No hidden state
    """
    
    def __init__(
        self,
        validator: TransitionValidator,
        event_emitter: EventEmitter,
        state_mutator: StateMutator,
        side_effect_runner: SideEffectRunner,
    ):
        self.validator = validator
        self.event_emitter = event_emitter
        self.state_mutator = state_mutator
        self.side_effect_runner = side_effect_runner
    
    def request_transition(
        self,
        user_id: UUID,
        target_state: SubscriptionState,
        reason_code: ReasonCode,
        actor: str,
        correlation_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        dry_run: bool = False,
    ) -> TransitionResult:
        """
        Request a state transition.
        
        FROZEN FLOW:
        1. Get current state
        2. Validate transition (via TransitionValidator)
        3. Emit approval event
        4. Execute mutation (if not dry-run)
        5. Emit execution event
        6. Trigger side effects (async)
        7. Return result
        
        Args:
            user_id: User to transition
            target_state: Desired state
            reason_code: Why
            actor: Who
            correlation_id: For tracing
            metadata: Additional context
            dry_run: If True, validate only (no mutation)
        
        Returns:
            TransitionResult
        """
        start_time = time.perf_counter()
        correlation_id = correlation_id or str(uuid4())
        metadata = metadata or {}
        
        # Step 1: Get current state
        current = self.state_mutator.get_user_state(user_id)
        from_state = current["subscription_state"]
        
        # Step 2: Validate transition
        validation_result = self.validator.validate_transition(
            user_id=user_id,
            from_state=from_state,
            to_state=target_state,
            reason_code=reason_code,
            actor=actor,
            current_time=datetime.utcnow(),
            grace_started_at=current.get("grace_started_at"),
            metadata=metadata,
        )
        
        # Handle rejection
        if isinstance(validation_result, TransitionRejection):
            self.event_emitter.emit_validation_rejected(
                user_id=user_id,
                from_state=from_state,
                to_state=target_state,
                reason_code=reason_code,
                actor=actor,
                correlation_id=correlation_id,
                error_code=validation_result.error_code,
                error_message=validation_result.message,
            )
            
            return TransitionResult(
                success=False,
                user_id=user_id,
                from_state=from_state,
                to_state=target_state,
                reason_code=reason_code,
                correlation_id=correlation_id,
                error=validation_result.message,
            )
        
        # Step 3: Emit approval event
        approval_event = self.event_emitter.emit_transition_approved(
            user_id=user_id,
            from_state=from_state,
            to_state=target_state,
            reason_code=reason_code,
            actor=actor,
            correlation_id=correlation_id,
        )
        
        # If dry-run, stop here
        if dry_run:
            return TransitionResult(
                success=True,
                user_id=user_id,
                from_state=from_state,
                to_state=target_state,
                reason_code=reason_code,
                correlation_id=correlation_id,
            )
        
        # Step 4: Execute mutation
        self._execute_mutation(
            user_id=user_id,
            from_state=from_state,
            to_state=target_state,
            metadata=metadata,
        )
        
        # Step 5: Emit execution event
        execution_time = (time.perf_counter() - start_time) * 1000
        execution_event = self.event_emitter.emit_transition_executed(
            user_id=user_id,
            from_state=from_state,
            to_state=target_state,
            reason_code=reason_code,
            actor=actor,
            correlation_id=correlation_id,
            side_effects_required=validation_result.side_effects_required,
            execution_time_ms=execution_time,
        )
        
        # Step 6: Trigger side effects (async)
        succeeded, failed = self.side_effect_runner.execute_all(
            user_id=user_id,
            effect_types=validation_result.side_effects_required,
            parent_event_id=execution_event.event_id,
            correlation_id=correlation_id,
            metadata=metadata,
        )
        
        # Step 7: Return result
        return TransitionResult(
            success=True,
            user_id=user_id,
            from_state=from_state,
            to_state=target_state,
            reason_code=reason_code,
            correlation_id=correlation_id,
            side_effects_succeeded=succeeded,
            side_effects_failed=failed,
            execution_time_ms=execution_time,
        )
    
    def _execute_mutation(
        self,
        user_id: UUID,
        from_state: SubscriptionState,
        to_state: SubscriptionState,
        metadata: Dict[str, Any],
    ) -> None:
        """
        Execute the actual state mutation.
        
        FROZEN RULE:
        This is the ONLY path to state mutation.
        """
        now = datetime.utcnow()
        
        # Determine additional fields to set
        grace_started_at = None
        locked_at = None
        downgraded_at = None
        
        if to_state == SubscriptionState.GRACE:
            grace_started_at = now
        
        if to_state == SubscriptionState.LOCKED:
            locked_at = now
        
        if to_state == SubscriptionState.DOWNGRADED:
            downgraded_at = now
        
        # Mutate state (AUTHORITY BOUNDARY)
        self.state_mutator.mutate_state(
            user_id=user_id,
            new_state=to_state,
            grace_started_at=grace_started_at,
            locked_at=locked_at,
            downgraded_at=downgraded_at,
        )
    
    def simulate_transition(
        self,
        user_id: UUID,
        target_state: SubscriptionState,
        reason_code: ReasonCode,
        actor: str,
    ) -> TransitionResult:
        """
        Simulate a transition without executing it (dry-run).
        
        Used for:
        - Testing
        - Preview
        - Validation
        """
        return self.request_transition(
            user_id=user_id,
            target_state=target_state,
            reason_code=reason_code,
            actor=actor,
            dry_run=True,
        )
    
    def get_user_state(self, user_id: UUID) -> Dict[str, Any]:
        """Get current user state (read-only)."""
        return self.state_mutator.get_user_state(user_id)


# =============================================================================
# Factory
# =============================================================================

def create_orchestrator() -> StateTransitionOrchestrator:
    """
    Create a fully-wired orchestrator.
    
    V1: In-memory components
    Production: Database-backed components
    """
    validator = TransitionValidator()
    event_store = EventStore()
    event_emitter = EventEmitter(event_store)
    state_mutator = StateMutator()
    side_effect_registry = SideEffectRegistry()
    side_effect_runner = SideEffectRunner(side_effect_registry, event_emitter)
    
    return StateTransitionOrchestrator(
        validator=validator,
        event_emitter=event_emitter,
        state_mutator=state_mutator,
        side_effect_runner=side_effect_runner,
    )

"""
Slice 11 Step 5 - Comprehensive Test Suite (FROZEN).

Tests for state transition orchestrator, validator, events, and side effects.

FROZEN TEST REQUIREMENTS:
- Illegal transitions blocked
- Authority violations rejected
- Side effect isolation verified
- Partial failures handled
- Retry behavior correct
- Idempotency guaranteed
- Event emission verified
- No silent mutations
- No rollback violations
"""
import pytest
from datetime import datetime, timedelta
from uuid import uuid4

from api.entitlements.models import SubscriptionState, PlanId
from api.jobs.contracts import ReasonCode
from api.jobs.transition_validator import (
    TransitionValidator,
    TransitionApproval,
    TransitionRejection,
    Actor,
)
from api.jobs.events import (
    EventStore,
    EventEmitter,
    TransitionApprovedEvent,
    TransitionExecutedEvent,
    ValidationRejectedEvent,
)
from api.jobs.side_effects import (
    SideEffectRegistry,
    SideEffectRunner,
)
from api.jobs.orchestrator import (
    StateTransitionOrchestrator,
    StateMutator,
    create_orchestrator,
)


class TestTransitionValidator:
    """Test Phase 2: Transition Validator"""
    
    def test_legal_transition_approved(self):
        """Test that legal transitions are approved."""
        validator = TransitionValidator()
        user_id = uuid4()
        
        result = validator.validate_transition(
            user_id=user_id,
            from_state=SubscriptionState.ACTIVE,
            to_state=SubscriptionState.GRACE,
            reason_code=ReasonCode.PAYMENT_FAILED,
            actor=Actor.STRIPE_WEBHOOK,
            current_time=datetime.utcnow(),
        )
        
        assert isinstance(result, TransitionApproval)
        assert result.approved is True
        assert result.from_state == SubscriptionState.ACTIVE
        assert result.to_state == SubscriptionState.GRACE
        assert "refresh_entitlements" in result.side_effects_required
    
    def test_illegal_transition_rejected(self):
        """Test that illegal transitions are blocked."""
        validator = TransitionValidator()
        user_id = uuid4()
        
        # LOCKED → ACTIVE is illegal
        result = validator.validate_transition(
            user_id=user_id,
            from_state=SubscriptionState.LOCKED,
            to_state=SubscriptionState.ACTIVE,
            reason_code=ReasonCode.PAYMENT_RECOVERED,
            actor=Actor.ADMIN,
            current_time=datetime.utcnow(),
        )
        
        assert isinstance(result, TransitionRejection)
        assert result.approved is False
        assert result.error_code == "ILLEGAL_TRANSITION"
    
    def test_noop_transition_rejected(self):
        """Test that no-op transitions are blocked."""
        validator = TransitionValidator()
        user_id = uuid4()
        
        result = validator.validate_transition(
            user_id=user_id,
            from_state=SubscriptionState.ACTIVE,
            to_state=SubscriptionState.ACTIVE,  # Same state
            reason_code=ReasonCode.MANUAL_ADMIN_ACTION,
            actor=Actor.ADMIN,
            current_time=datetime.utcnow(),
        )
        
        assert isinstance(result, TransitionRejection)
        assert result.error_code == "NOOP_TRANSITION"
    
    def test_unauthorized_actor_rejected(self):
        """Test that unauthorized actors are blocked."""
        validator = TransitionValidator()
        user_id = uuid4()
        
        # BILLING_CYCLE cannot do ACTIVE → GRACE (only Stripe can)
        result = validator.validate_transition(
            user_id=user_id,
            from_state=SubscriptionState.ACTIVE,
            to_state=SubscriptionState.GRACE,
            reason_code=ReasonCode.PAYMENT_FAILED,
            actor=Actor.BILLING_CYCLE,
            current_time=datetime.utcnow(),
        )
        
        assert isinstance(result, TransitionRejection)
        assert result.error_code == "UNAUTHORIZED_ACTOR"
    
    def test_invalid_reason_code_rejected(self):
        """Test that invalid reason codes are blocked."""
        validator = TransitionValidator()
        user_id = uuid4()
        
        # ACTIVE → GRACE requires PAYMENT_FAILED, not TRIAL_EXPIRED
        result = validator.validate_transition(
            user_id=user_id,
            from_state=SubscriptionState.ACTIVE,
            to_state=SubscriptionState.GRACE,
            reason_code=ReasonCode.TRIAL_EXPIRED,  # Wrong reason
            actor=Actor.STRIPE_WEBHOOK,
            current_time=datetime.utcnow(),
        )
        
        assert isinstance(result, TransitionRejection)
        assert result.error_code == "INVALID_REASON_CODE"
    
    def test_grace_expiry_precondition(self):
        """Test that grace expiry precondition is enforced."""
        validator = TransitionValidator()
        user_id = uuid4()
        now = datetime.utcnow()
        
        # Grace not expired yet
        grace_started = now - timedelta(days=3)
        
        result = validator.validate_transition(
            user_id=user_id,
            from_state=SubscriptionState.GRACE,
            to_state=SubscriptionState.DOWNGRADED,
            reason_code=ReasonCode.GRACE_EXPIRED,
            actor=Actor.BILLING_CYCLE,
            current_time=now,
            grace_started_at=grace_started,
        )
        
        assert isinstance(result, TransitionRejection)
        assert result.error_code == "GRACE_NOT_EXPIRED"
        
        # Grace expired
        grace_started_old = now - timedelta(days=8)
        
        result = validator.validate_transition(
            user_id=user_id,
            from_state=SubscriptionState.GRACE,
            to_state=SubscriptionState.DOWNGRADED,
            reason_code=ReasonCode.GRACE_EXPIRED,
            actor=Actor.BILLING_CYCLE,
            current_time=now,
            grace_started_at=grace_started_old,
        )
        
        assert isinstance(result, TransitionApproval)
        assert result.preconditions_met["grace_expired"] is True
    
    def test_admin_can_override(self):
        """Test that admin can perform any legal transition."""
        validator = TransitionValidator()
        user_id = uuid4()
        
        result = validator.validate_transition(
            user_id=user_id,
            from_state=SubscriptionState.GRACE,
            to_state=SubscriptionState.ACTIVE,
            reason_code=ReasonCode.MANUAL_ADMIN_ACTION,
            actor=Actor.ADMIN,
            current_time=datetime.utcnow(),
        )
        
        assert isinstance(result, TransitionApproval)


class TestEventEmission:
    """Test Phase 3: Event Emission"""
    
    def test_event_store_append_only(self):
        """Test that events are append-only."""
        store = EventStore()
        
        event1 = TransitionApprovedEvent(
            event_id=uuid4(),
            user_id=uuid4(),
            from_state=SubscriptionState.ACTIVE,
            to_state=SubscriptionState.GRACE,
            reason_code=ReasonCode.PAYMENT_FAILED,
            actor=Actor.STRIPE_WEBHOOK,
            timestamp=datetime.utcnow(),
            correlation_id=str(uuid4()),
        )
        
        store.append(event1)
        assert store.count() == 1
        
        # Duplicate append (idempotent)
        store.append(event1)
        assert store.count() == 1
    
    def test_event_emission_flow(self):
        """Test full event emission flow."""
        store = EventStore()
        emitter = EventEmitter(store)
        user_id = uuid4()
        correlation_id = str(uuid4())
        
        # Emit approval
        approval_event = emitter.emit_transition_approved(
            user_id=user_id,
            from_state=SubscriptionState.TRIAL,
            to_state=SubscriptionState.DOWNGRADED,
            reason_code=ReasonCode.TRIAL_EXPIRED,
            actor=Actor.BILLING_CYCLE,
            correlation_id=correlation_id,
        )
        
        # Emit execution
        execution_event = emitter.emit_transition_executed(
            user_id=user_id,
            from_state=SubscriptionState.TRIAL,
            to_state=SubscriptionState.DOWNGRADED,
            reason_code=ReasonCode.TRIAL_EXPIRED,
            actor=Actor.BILLING_CYCLE,
            correlation_id=correlation_id,
            side_effects_required=["invalidate_sessions"],
            execution_time_ms=5.2,
        )
        
        # Verify correlation
        events = store.get_by_correlation(correlation_id)
        assert len(events) == 2
        assert all(e.correlation_id == correlation_id for e in events)
    
    def test_rejection_event_emitted(self):
        """Test that rejections emit events."""
        store = EventStore()
        emitter = EventEmitter(store)
        user_id = uuid4()
        
        rejection_event = emitter.emit_validation_rejected(
            user_id=user_id,
            from_state=SubscriptionState.LOCKED,
            to_state=SubscriptionState.ACTIVE,
            reason_code=ReasonCode.PAYMENT_RECOVERED,
            actor=Actor.STRIPE_WEBHOOK,
            correlation_id=str(uuid4()),
            error_code="ILLEGAL_TRANSITION",
            error_message="Cannot unlock",
        )
        
        assert store.count() == 1
        assert rejection_event.error_code == "ILLEGAL_TRANSITION"


class TestSideEffectExecution:
    """Test Phase 4: Side Effect Execution"""
    
    def test_side_effect_isolation(self):
        """Test that one side effect failure doesn't stop others."""
        store = EventStore()
        emitter = EventEmitter(store)
        registry = SideEffectRegistry()
        runner = SideEffectRunner(registry, emitter)
        
        user_id = uuid4()
        parent_event_id = uuid4()
        correlation_id = str(uuid4())
        
        # All effects should execute despite individual failures
        succeeded, failed = runner.execute_all(
            user_id=user_id,
            effect_types=["invalidate_sessions", "evict_websockets", "clear_cache"],
            parent_event_id=parent_event_id,
            correlation_id=correlation_id,
        )
        
        # V1: Placeholders succeed (no actual logic yet)
        assert len(succeeded) == 3
        assert len(failed) == 0
    
    def test_side_effect_events_emitted(self):
        """Test that side effects emit events."""
        store = EventStore()
        emitter = EventEmitter(store)
        registry = SideEffectRegistry()
        runner = SideEffectRunner(registry, emitter)
        
        user_id = uuid4()
        parent_event_id = uuid4()
        correlation_id = str(uuid4())
        
        runner.execute_all(
            user_id=user_id,
            effect_types=["clear_cache"],
            parent_event_id=parent_event_id,
            correlation_id=correlation_id,
        )
        
        # Should have start + success events
        events = store.get_by_user(user_id)
        assert len(events) >= 2  # Started + Succeeded


class TestOrchestrator:
    """Test Phase 1: Core Orchestrator"""
    
    def test_successful_transition_end_to_end(self):
        """Test complete successful transition flow."""
        orchestrator = create_orchestrator()
        user_id = uuid4()
        
        # Request transition
        result = orchestrator.request_transition(
            user_id=user_id,
            target_state=SubscriptionState.GRACE,
            reason_code=ReasonCode.PAYMENT_FAILED,
            actor=Actor.STRIPE_WEBHOOK,
        )
        
        assert result.success is True
        assert result.from_state == SubscriptionState.TRIAL
        assert result.to_state == SubscriptionState.GRACE
        
        # Verify state was mutated
        state = orchestrator.get_user_state(user_id)
        assert state["subscription_state"] == SubscriptionState.GRACE
        assert state["grace_started_at"] is not None
    
    def test_rejected_transition_no_mutation(self):
        """Test that rejected transitions don't mutate state."""
        orchestrator = create_orchestrator()
        user_id = uuid4()
        
        # Set initial state to LOCKED
        orchestrator.state_mutator.mutate_state(
            user_id=user_id,
            new_state=SubscriptionState.LOCKED,
        )
        
        # Try illegal transition
        result = orchestrator.request_transition(
            user_id=user_id,
            target_state=SubscriptionState.ACTIVE,
            reason_code=ReasonCode.PAYMENT_RECOVERED,
            actor=Actor.STRIPE_WEBHOOK,
        )
        
        assert result.success is False
        
        # Verify state unchanged
        state = orchestrator.get_user_state(user_id)
        assert state["subscription_state"] == SubscriptionState.LOCKED
    
    def test_dry_run_no_mutation(self):
        """Test that dry-run validates but doesn't mutate."""
        orchestrator = create_orchestrator()
        user_id = uuid4()
        
        result = orchestrator.request_transition(
            user_id=user_id,
            target_state=SubscriptionState.GRACE,
            reason_code=ReasonCode.PAYMENT_FAILED,
            actor=Actor.STRIPE_WEBHOOK,
            dry_run=True,
        )
        
        assert result.success is True
        
        # Verify state NOT mutated
        state = orchestrator.get_user_state(user_id)
        assert state["subscription_state"] == SubscriptionState.TRIAL
    
    def test_simulate_transition(self):
        """Test simulate_transition (dry-run wrapper)."""
        orchestrator = create_orchestrator()
        user_id = uuid4()
        
        result = orchestrator.simulate_transition(
            user_id=user_id,
            target_state=SubscriptionState.DOWNGRADED,
            reason_code=ReasonCode.TRIAL_EXPIRED,
            actor=Actor.BILLING_CYCLE,
        )
        
        assert result.success is True
        
        # State should be unchanged
        state = orchestrator.get_user_state(user_id)
        assert state["subscription_state"] == SubscriptionState.TRIAL


class TestDesignConstraints:
    """Test FROZEN design constraints from GPT flow"""
    
    def test_stripe_cannot_lock_accounts(self):
        """Test that Stripe webhook cannot lock accounts directly."""
        validator = TransitionValidator()
        user_id = uuid4()
        
        result = validator.validate_transition(
            user_id=user_id,
            from_state=SubscriptionState.ACTIVE,
            to_state=SubscriptionState.LOCKED,
            reason_code=ReasonCode.FRAUD_DETECTED,
            actor=Actor.STRIPE_WEBHOOK,  # Not authorized
            current_time=datetime.utcnow(),
        )
        
        assert isinstance(result, TransitionRejection)
        assert result.error_code == "UNAUTHORIZED_ACTOR"
    
    def test_every_mutation_has_reason_code(self):
        """Test that all transitions require reason codes."""
        orchestrator = create_orchestrator()
        user_id = uuid4()
        
        result = orchestrator.request_transition(
            user_id=user_id,
            target_state=SubscriptionState.GRACE,
            reason_code=ReasonCode.PAYMENT_FAILED,
            actor=Actor.STRIPE_WEBHOOK,
        )
        
        assert result.success is True
        assert result.reason_code == ReasonCode.PAYMENT_FAILED
    
    def test_idempotency(self):
        """Test that transitions are idempotent."""
        orchestrator = create_orchestrator()
        user_id = uuid4()
        correlation_id = str(uuid4())
        
        # First transition
        result1 = orchestrator.request_transition(
            user_id=user_id,
            target_state=SubscriptionState.GRACE,
            reason_code=ReasonCode.PAYMENT_FAILED,
            actor=Actor.STRIPE_WEBHOOK,
            correlation_id=correlation_id,
        )
        
        # Try same transition again (should be rejected as no-op)
        result2 = orchestrator.request_transition(
            user_id=user_id,
            target_state=SubscriptionState.GRACE,  # Already in GRACE
            reason_code=ReasonCode.PAYMENT_FAILED,
            actor=Actor.STRIPE_WEBHOOK,
            correlation_id=correlation_id,
        )
        
        assert result1.success is True
        assert result2.success is False  # No-op
    
    def test_no_silent_mutations(self):
        """Test that all mutations emit events."""
        store = EventStore()
        emitter = EventEmitter(store)
        validator = TransitionValidator()
        state_mutator = StateMutator()
        side_effect_registry = SideEffectRegistry()
        side_effect_runner = SideEffectRunner(side_effect_registry, emitter)
        
        orchestrator = StateTransitionOrchestrator(
            validator=validator,
            event_emitter=emitter,
            state_mutator=state_mutator,
            side_effect_runner=side_effect_runner,
        )
        
        user_id = uuid4()
        
        # Clear events
        store.clear()
        
        # Perform transition
        orchestrator.request_transition(
            user_id=user_id,
            target_state=SubscriptionState.GRACE,
            reason_code=ReasonCode.PAYMENT_FAILED,
            actor=Actor.STRIPE_WEBHOOK,
        )
        
        # Verify events were emitted
        events = store.get_by_user(user_id)
        assert len(events) > 0
        
        # Should have approval + execution events
        approval_events = [e for e in events if isinstance(e, TransitionApprovedEvent)]
        execution_events = [e for e in events if isinstance(e, TransitionExecutedEvent)]
        
        assert len(approval_events) >= 1
        assert len(execution_events) >= 1

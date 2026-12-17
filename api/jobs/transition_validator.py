"""
Slice 11 Step 5 - Phase 2: Transition Validator (FROZEN).

The Transition Validator is the legal system of the product.
It decides: "Is this state change legal?"

Authority: Read-only. Cannot mutate. Cannot execute. Cannot notify.
Output: Approval or Rejection with explicit reasoning.

FROZEN RULES:
- All transitions must be explicitly allowed
- Actor authority must be enforced
- Reason codes must be validated
- Preconditions must be checked
- No silent transitions
- No implicit approvals
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional, List, Dict
from uuid import UUID

from api.entitlements.models import SubscriptionState, PlanId
from api.jobs.contracts import ReasonCode


# =============================================================================
# Legal Transition Matrix (FROZEN)
# =============================================================================

LEGAL_TRANSITIONS: Dict[SubscriptionState, List[SubscriptionState]] = {
    SubscriptionState.ACTIVE: [
        SubscriptionState.GRACE,
        SubscriptionState.PAST_DUE,
        SubscriptionState.LOCKED,
        SubscriptionState.CANCELED,
    ],
    SubscriptionState.TRIAL: [
        SubscriptionState.ACTIVE,
        SubscriptionState.GRACE,
        SubscriptionState.DOWNGRADED,
        SubscriptionState.LOCKED,
        SubscriptionState.CANCELED,
    ],
    SubscriptionState.GRACE: [
        SubscriptionState.ACTIVE,
        SubscriptionState.DOWNGRADED,
        SubscriptionState.LOCKED,
        SubscriptionState.CANCELED,
    ],
    SubscriptionState.PAST_DUE: [
        SubscriptionState.ACTIVE,
        SubscriptionState.GRACE,
        SubscriptionState.LOCKED,
        SubscriptionState.CANCELED,
    ],
    SubscriptionState.DOWNGRADED: [
        SubscriptionState.ACTIVE,
        SubscriptionState.TRIAL,
        SubscriptionState.LOCKED,
    ],
    SubscriptionState.LOCKED: [
        # LOCKED is terminal - can only unlock via manual admin
        SubscriptionState.DOWNGRADED,  # Admin unlock to free tier
    ],
    SubscriptionState.CANCELED: [
        # CANCELED is terminal - cannot reactivate
    ],
}


# =============================================================================
# Actor Authority (FROZEN)
# =============================================================================

class Actor(str):
    """Valid actors that can request transitions."""
    STRIPE_WEBHOOK = "stripe_webhook"  # Historical - kept for old data
    PLATFORM_BILLING = "platform_billing"  # NEW: Google Play / Apple App Store
    BILLING_CYCLE = "billing_cycle"
    ABUSE_SCAN = "abuse_scan"
    CREDIT_RECONCILE = "credit_reconcile"
    ADMIN = "admin"
    SYSTEM = "system"


ACTOR_PERMISSIONS: Dict[str, List[tuple[SubscriptionState, SubscriptionState]]] = {
    Actor.STRIPE_WEBHOOK: [
        # Historical - same permissions as PLATFORM_BILLING
        (SubscriptionState.ACTIVE, SubscriptionState.GRACE),
        (SubscriptionState.ACTIVE, SubscriptionState.PAST_DUE),
        (SubscriptionState.TRIAL, SubscriptionState.GRACE),
        (SubscriptionState.GRACE, SubscriptionState.ACTIVE),
        (SubscriptionState.PAST_DUE, SubscriptionState.ACTIVE),
        (SubscriptionState.PAST_DUE, SubscriptionState.GRACE),
    ],
    Actor.PLATFORM_BILLING: [
        # Platform billing (Google/Apple) - same as Stripe
        (SubscriptionState.ACTIVE, SubscriptionState.GRACE),
        (SubscriptionState.ACTIVE, SubscriptionState.PAST_DUE),
        (SubscriptionState.TRIAL, SubscriptionState.GRACE),
        (SubscriptionState.GRACE, SubscriptionState.ACTIVE),
        (SubscriptionState.PAST_DUE, SubscriptionState.ACTIVE),
        (SubscriptionState.PAST_DUE, SubscriptionState.GRACE),
    ],
    Actor.BILLING_CYCLE: [
        (SubscriptionState.TRIAL, SubscriptionState.DOWNGRADED),
        (SubscriptionState.GRACE, SubscriptionState.DOWNGRADED),
        (SubscriptionState.CANCELED, SubscriptionState.LOCKED),
    ],
    Actor.ABUSE_SCAN: [
        # Can lock from any state
        (SubscriptionState.ACTIVE, SubscriptionState.LOCKED),
        (SubscriptionState.TRIAL, SubscriptionState.LOCKED),
        (SubscriptionState.GRACE, SubscriptionState.LOCKED),
        (SubscriptionState.PAST_DUE, SubscriptionState.LOCKED),
        (SubscriptionState.DOWNGRADED, SubscriptionState.LOCKED),
    ],
    Actor.CREDIT_RECONCILE: [
        (SubscriptionState.ACTIVE, SubscriptionState.LOCKED),
        (SubscriptionState.GRACE, SubscriptionState.LOCKED),
    ],
    Actor.ADMIN: [
        # Admin can do any legal transition
        # Checked separately
    ],
    Actor.SYSTEM: [
        # System can do any legal transition for reconciliation
        # Checked separately
    ],
}


# =============================================================================
# Reason Code Validation (FROZEN)
# =============================================================================

REQUIRED_REASON_CODES: Dict[tuple[SubscriptionState, SubscriptionState], List[ReasonCode]] = {
    (SubscriptionState.ACTIVE, SubscriptionState.GRACE): [
        ReasonCode.PAYMENT_FAILED,
    ],
    (SubscriptionState.ACTIVE, SubscriptionState.PAST_DUE): [
        ReasonCode.PAYMENT_FAILED,
        ReasonCode.PAYMENT_RETRY_FAILED,
    ],
    (SubscriptionState.GRACE, SubscriptionState.ACTIVE): [
        ReasonCode.PAYMENT_RECOVERED,
    ],
    (SubscriptionState.GRACE, SubscriptionState.DOWNGRADED): [
        ReasonCode.GRACE_EXPIRED,
        ReasonCode.GRACE_ABUSE,
    ],
    (SubscriptionState.TRIAL, SubscriptionState.DOWNGRADED): [
        ReasonCode.TRIAL_EXPIRED,
    ],
    (SubscriptionState.PAST_DUE, SubscriptionState.ACTIVE): [
        ReasonCode.PAYMENT_RECOVERED,
    ],
    (SubscriptionState.PAST_DUE, SubscriptionState.GRACE): [
        ReasonCode.PAYMENT_RETRY_FAILED,
    ],
    (SubscriptionState.DOWNGRADED, SubscriptionState.ACTIVE): [
        ReasonCode.USER_UPGRADED,
        ReasonCode.PAYMENT_RECOVERED,
    ],
    # LOCKED transitions
    (SubscriptionState.ACTIVE, SubscriptionState.LOCKED): [
        ReasonCode.FRAUD_DETECTED,
        ReasonCode.CHARGEBACK,
        ReasonCode.CREDIT_ANOMALY,
        ReasonCode.GRACE_ABUSE,
    ],
    (SubscriptionState.GRACE, SubscriptionState.LOCKED): [
        ReasonCode.FRAUD_DETECTED,
        ReasonCode.CHARGEBACK,
        ReasonCode.GRACE_ABUSE,
    ],
    (SubscriptionState.LOCKED, SubscriptionState.DOWNGRADED): [
        ReasonCode.MANUAL_UNLOCK,
    ],
}


# =============================================================================
# Validation Results
# =============================================================================

@dataclass(frozen=True)
class TransitionApproval:
    """Successful validation result."""
    from_state: SubscriptionState
    to_state: SubscriptionState
    reason_code: ReasonCode
    actor: str
    approved: bool = True
    side_effects_required: List[str] = field(default_factory=list)
    preconditions_met: Dict[str, bool] = field(default_factory=dict)


@dataclass(frozen=True)
class TransitionRejection:
    """Failed validation result."""
    error_code: str
    message: str
    from_state: SubscriptionState
    to_state: SubscriptionState
    actor: str
    approved: bool = False
    reason_code: Optional[ReasonCode] = None


# =============================================================================
# Transition Validator
# =============================================================================

class TransitionValidator:
    """
    Pure, deterministic state transition validator.
    
    FROZEN RULES:
    - All transitions must be explicitly allowed
    - Actor authority must be enforced
    - Reason codes must be validated
    - Preconditions must be checked
    - No-ops must be rejected
    - No side effects
    - No DB access
    - No external calls
    - Clock is passed in (no datetime.now())
    
    This is the legal system. It only decides legality.
    """
    
    def validate_transition(
        self,
        user_id: UUID,
        from_state: SubscriptionState,
        to_state: SubscriptionState,
        reason_code: ReasonCode,
        actor: str,
        current_time: datetime,
        grace_started_at: Optional[datetime] = None,
        metadata: Optional[Dict] = None,
    ) -> TransitionApproval | TransitionRejection:
        """
        Validate a requested state transition.
        
        Args:
            user_id: User affected
            from_state: Current state
            to_state: Requested state
            reason_code: Why
            actor: Who
            current_time: Timestamp (injected for determinism)
            grace_started_at: Grace period start (if applicable)
            metadata: Additional context
        
        Returns:
            TransitionApproval or TransitionRejection
        """
        metadata = metadata or {}
        
        # Check 1: No-op detection
        if from_state == to_state:
            return TransitionRejection(
                error_code="NOOP_TRANSITION",
                message=f"Cannot transition from {from_state} to {to_state} (same state)",
                from_state=from_state,
                to_state=to_state,
                actor=actor,
                reason_code=reason_code,
            )
        
        # Check 2: Legal transition matrix
        if to_state not in LEGAL_TRANSITIONS.get(from_state, []):
            return TransitionRejection(
                error_code="ILLEGAL_TRANSITION",
                message=f"Transition {from_state} → {to_state} is not allowed",
                from_state=from_state,
                to_state=to_state,
                actor=actor,
                reason_code=reason_code,
            )
        
        # Check 3: Actor authority
        if actor not in [Actor.ADMIN, Actor.SYSTEM]:
            allowed_transitions = ACTOR_PERMISSIONS.get(actor, [])
            if (from_state, to_state) not in allowed_transitions:
                return TransitionRejection(
                    error_code="UNAUTHORIZED_ACTOR",
                    message=f"Actor '{actor}' cannot request {from_state} → {to_state}",
                    from_state=from_state,
                    to_state=to_state,
                    actor=actor,
                    reason_code=reason_code,
                )
        
        # Check 4: Reason code validity
        # Admin can use any reason code for manual overrides
        if actor not in [Actor.ADMIN, Actor.SYSTEM]:
            required_reasons = REQUIRED_REASON_CODES.get((from_state, to_state), [])
            if required_reasons and reason_code not in required_reasons:
                return TransitionRejection(
                    error_code="INVALID_REASON_CODE",
                    message=f"Reason '{reason_code}' not valid for {from_state} → {to_state}. Expected one of: {required_reasons}",
                    from_state=from_state,
                    to_state=to_state,
                    actor=actor,
                    reason_code=reason_code,
                )
        
        # Check 5: Preconditions
        preconditions_met = {}
        
        # Grace expiry precondition
        if from_state == SubscriptionState.GRACE and to_state == SubscriptionState.DOWNGRADED:
            if grace_started_at is None:
                return TransitionRejection(
                    error_code="MISSING_GRACE_TIMESTAMP",
                    message="grace_started_at required for GRACE → DOWNGRADED",
                    from_state=from_state,
                    to_state=to_state,
                    actor=actor,
                    reason_code=reason_code,
                )
            
            grace_duration = timedelta(days=7)
            grace_expired = current_time >= (grace_started_at + grace_duration)
            preconditions_met["grace_expired"] = grace_expired
            
            if not grace_expired and reason_code == ReasonCode.GRACE_EXPIRED:
                return TransitionRejection(
                    error_code="GRACE_NOT_EXPIRED",
                    message=f"Grace period not expired yet (started {grace_started_at}, needs 7 days)",
                    from_state=from_state,
                    to_state=to_state,
                    actor=actor,
                    reason_code=reason_code,
                )
        
        # Determine side effects
        side_effects = self._determine_side_effects(from_state, to_state)
        
        return TransitionApproval(
            from_state=from_state,
            to_state=to_state,
            reason_code=reason_code,
            actor=actor,
            side_effects_required=side_effects,
            preconditions_met=preconditions_met,
        )
    
    def _determine_side_effects(
        self,
        from_state: SubscriptionState,
        to_state: SubscriptionState,
    ) -> List[str]:
        """
        Determine which side effects are required for this transition.
        
        This is declarative - effects are not executed here.
        """
        effects = []
        
        # Always refresh entitlements on state change
        effects.append("refresh_entitlements")
        
        # Session invalidation for downgrade/lock
        if to_state in [SubscriptionState.DOWNGRADED, SubscriptionState.LOCKED]:
            effects.append("invalidate_sessions")
            effects.append("evict_websockets")
        
        # Plan changes require cache clear
        effects.append("clear_cache")
        
        # LOCKED requires token revocation
        if to_state == SubscriptionState.LOCKED:
            effects.append("revoke_api_tokens")
        
        return effects

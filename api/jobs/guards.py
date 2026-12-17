"""
Runtime Violation Guards - Hard Fails for Frozen Design Rules.

FROZEN DESIGN: Guards enforce frozen rules at runtime with hard fails.

GUARDS:
1. Authority Guard - Only StateMutator can write subscription state
2. Illegal Transition Guard - Block transitions not in legal matrix
3. Silent Mutation Guard - All mutations must have reason codes
4. Stripe Authority Guard - Stripe cannot lock/cancel accounts

All violations → ValueError with descriptive message
"""
from typing import Dict, Any
from uuid import UUID

from api.entitlements.models import SubscriptionState
from api.jobs.contracts import ReasonCode, Actor
from api.jobs.transition_validator import LEGAL_TRANSITIONS, ACTOR_PERMISSIONS


class AuthorityViolationError(ValueError):
    """Raised when authority boundary is violated."""
    pass


class IllegalTransitionError(ValueError):
    """Raised when illegal state transition is attempted."""
    pass


class SilentMutationError(ValueError):
    """Raised when mutation lacks reason code."""
    pass


class StripeAuthorityError(ValueError):
    """Raised when Stripe attempts unauthorized action."""
    pass


# =============================================================================
# Authority Guard
# =============================================================================

class AuthorityGuard:
    """
    Enforce: ONLY StateMutator can write subscription_state, plan_id,
    grace_started_at, locked_at, downgraded_at.
    
    Usage:
        guard = AuthorityGuard(allowed_caller="StateMutator")
        guard.check_write_authority(field_name="subscription_state")
    """
    
    PROTECTED_FIELDS = {
        "subscription_state",
        "plan_id",
        "grace_started_at",
        "locked_at",
        "downgraded_at",
    }
    
    def __init__(self, allowed_caller: str):
        self.allowed_caller = allowed_caller
    
    def check_write_authority(self, field_name: str, caller: str = None):
        """
        Check if caller has authority to write field.
        
        Args:
            field_name: Field being written
            caller: Name of calling component
            
        Raises:
            AuthorityViolationError: If caller is not authorized
        """
        if field_name in self.PROTECTED_FIELDS:
            if caller != self.allowed_caller:
                raise AuthorityViolationError(
                    f"AUTHORITY VIOLATION: Field '{field_name}' can only be "
                    f"written by {self.allowed_caller}, not '{caller}'. "
                    f"This violates Step 5 frozen design."
                )


# =============================================================================
# Illegal Transition Guard
# =============================================================================

class IllegalTransitionGuard:
    """
    Enforce: Only transitions in LEGAL_TRANSITIONS matrix are allowed.
    
    Usage:
        guard = IllegalTransitionGuard()
        guard.check_transition(from_state=ACTIVE, to_state=LOCKED)
    """
    
    def check_transition(
        self,
        from_state: SubscriptionState,
        to_state: SubscriptionState,
    ):
        """
        Check if transition is legal per frozen matrix.
        
        Args:
            from_state: Current state
            to_state: Target state
            
        Raises:
            IllegalTransitionError: If transition is not in legal matrix
        """
        if from_state == to_state:
            # No-op transitions are rejected by validator, not guard
            return
        
        allowed_targets = LEGAL_TRANSITIONS.get(from_state, set())
        
        if to_state not in allowed_targets:
            raise IllegalTransitionError(
                f"ILLEGAL TRANSITION: {from_state.value} → {to_state.value} "
                f"is not in frozen legal transition matrix. "
                f"Allowed targets from {from_state.value}: "
                f"{[s.value for s in allowed_targets]}"
            )


# =============================================================================
# Silent Mutation Guard
# =============================================================================

class SilentMutationGuard:
    """
    Enforce: All state mutations must have a ReasonCode.
    
    Usage:
        guard = SilentMutationGuard()
        guard.check_has_reason(reason=reason_code)
    """
    
    def check_has_reason(self, reason: ReasonCode = None):
        """
        Check that mutation has reason code.
        
        Args:
            reason: ReasonCode for mutation
            
        Raises:
            SilentMutationError: If reason is None
        """
        if reason is None:
            raise SilentMutationError(
                "SILENT MUTATION: All state transitions must have a ReasonCode. "
                "This violates the frozen audit trail requirement."
            )
        
        if not isinstance(reason, ReasonCode):
            raise SilentMutationError(
                f"INVALID REASON: Expected ReasonCode, got {type(reason).__name__}. "
                f"All mutations must use frozen ReasonCode enum."
            )


# =============================================================================
# Payment Provider Authority Guard (Generalized)
# =============================================================================

class PaymentProviderAuthorityGuard:
    """
    Enforce: Payment providers (Stripe, Platform Billing) cannot lock or cancel accounts.
    
    Payment providers can only:
    - Report payment success (GRACE → ACTIVE, TRIAL → ACTIVE)
    - Report payment failure (ACTIVE → GRACE, TRIAL → GRACE)
    
    Payment providers CANNOT:
    - Lock accounts (requires ADMIN or ABUSE_SCAN)
    - Cancel subscriptions (requires ADMIN)
    - Downgrade accounts (requires BILLING_CYCLE)
    
    Supported providers:
    - STRIPE_WEBHOOK (historical)
    - PLATFORM_BILLING (Google Play / Apple App Store)
    
    Usage:
        guard = PaymentProviderAuthorityGuard()
        guard.check_provider_transition(to_state=LOCKED, actor=PLATFORM_BILLING)
    """
    
    PAYMENT_PROVIDER_ACTORS = {
        Actor.STRIPE_WEBHOOK,      # Historical
        Actor.PLATFORM_BILLING,    # Current
    }
    
    PROVIDER_ALLOWED_TARGETS = {
        SubscriptionState.ACTIVE,  # Payment succeeded
        SubscriptionState.GRACE,   # Payment failed
    }
    
    def check_provider_transition(
        self,
        to_state: SubscriptionState,
        actor: Actor,
    ):
        """
        Check if payment provider is attempting unauthorized transition.
        
        Args:
            to_state: Target state
            actor: Actor requesting transition
            
        Raises:
            StripeAuthorityError: If provider attempts unauthorized state
        """
        if actor not in self.PAYMENT_PROVIDER_ACTORS:
            # Not a payment provider, allow
            return
        
        if to_state not in self.PROVIDER_ALLOWED_TARGETS:
            raise StripeAuthorityError(
                f"PAYMENT PROVIDER AUTHORITY VIOLATION: {actor} cannot transition "
                f"to {to_state.value}. Payment providers can only report billing FACTS "
                f"(payment success → ACTIVE, payment failure → GRACE). "
                f"Other transitions require ADMIN, BILLING_CYCLE, or ABUSE_SCAN actors."
            )
    
    # Legacy method name for backward compatibility
    def check_stripe_transition(self, to_state: SubscriptionState, actor: Actor):
        """Legacy method - calls check_provider_transition."""
        return self.check_provider_transition(to_state, actor)


# Backward compatibility alias
StripeAuthorityGuard = PaymentProviderAuthorityGuard


# =============================================================================
# Guard Registry
# =============================================================================

class GuardRegistry:
    """
    Registry of all runtime guards.
    
    Usage:
        guards = GuardRegistry()
        guards.check_all(
            caller="StateMutator",
            field="subscription_state",
            from_state=ACTIVE,
            to_state=LOCKED,
            reason=ReasonCode.ABUSE_DETECTED,
            actor=Actor.ABUSE_SCAN,
        )
    """
    
    def __init__(self):
        self.authority_guard = AuthorityGuard(allowed_caller="StateMutator")
        self.transition_guard = IllegalTransitionGuard()
        self.mutation_guard = SilentMutationGuard()
        self.stripe_guard = StripeAuthorityGuard()
    
    def check_all(
        self,
        caller: str,
        field: str,
        from_state: SubscriptionState,
        to_state: SubscriptionState,
        reason: ReasonCode,
        actor: Actor,
    ):
        """
        Run all guards.
        
        Raises appropriate error if any guard fails.
        """
        self.authority_guard.check_write_authority(field, caller)
        self.transition_guard.check_transition(from_state, to_state)
        self.mutation_guard.check_has_reason(reason)
        self.stripe_guard.check_stripe_transition(to_state, actor)

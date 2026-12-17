"""
Billing repository - persistence layer for billing state.
"""
from typing import Optional
from uuid import UUID
from datetime import datetime, date

from api.billing.models import BillingState
from api.entitlements.models import SubscriptionState


class BillingRepository:
    """
    Repository for billing state.
    
    Integrates with Slice 11 state mutator.
    V1: In-memory storage
    Production: PostgreSQL
    """
    
    def __init__(self):
        # In-memory storage for V1
        self._billing_states: dict[UUID, BillingState] = {}
    
    def save_billing_state(self, state: BillingState):
        """Save billing state."""
        self._billing_states[state.user_id] = state
    
    def get_billing_state(self, user_id: UUID) -> Optional[BillingState]:
        """Get billing state by user ID."""
        return self._billing_states.get(user_id)
    
    def create_initial_state(self, user_id: UUID) -> BillingState:
        """
        Create initial billing state for new user.
        
        Args:
            user_id: User ID
            
        Returns:
            New billing state in TRIAL
        """
        state = BillingState(
            user_id=user_id,
            subscription_state=SubscriptionState.TRIAL,
            grace_started_at=None,
            locked_at=None,
            last_payment_failed_at=None,
            grace_cycles=0,
            credits_remaining=0,
            last_refill_date=None,
        )
        self._billing_states[user_id] = state
        return state
    
    def update_subscription_state(
        self,
        user_id: UUID,
        subscription_state: SubscriptionState,
        grace_started_at: Optional[datetime] = None,
        locked_at: Optional[datetime] = None,
    ) -> BillingState:
        """
        Update subscription state.
        
        Args:
            user_id: User ID
            subscription_state: New subscription state
            grace_started_at: Grace start timestamp (if entering GRACE)
            locked_at: Lock timestamp (if entering LOCKED)
            
        Returns:
            Updated billing state
        """
        current = self.get_billing_state(user_id)
        if not current:
            current = self.create_initial_state(user_id)
        
        # Track grace cycles
        grace_cycles = current.grace_cycles
        if subscription_state == SubscriptionState.GRACE and current.subscription_state != SubscriptionState.GRACE:
            grace_cycles += 1
        
        updated = BillingState(
            user_id=user_id,
            subscription_state=subscription_state,
            grace_started_at=grace_started_at or current.grace_started_at,
            locked_at=locked_at or current.locked_at,
            last_payment_failed_at=current.last_payment_failed_at,
            grace_cycles=grace_cycles,
            credits_remaining=current.credits_remaining,
            last_refill_date=current.last_refill_date,
        )
        
        self._billing_states[user_id] = updated
        return updated
    
    def update_credits(
        self,
        user_id: UUID,
        credits: int,
        refill_date: Optional[date] = None,
    ) -> BillingState:
        """
        Update user credits.
        
        Args:
            user_id: User ID
            credits: New credit balance
            refill_date: Refill date (if this is a refill)
            
        Returns:
            Updated billing state
        """
        current = self.get_billing_state(user_id)
        if not current:
            current = self.create_initial_state(user_id)
        
        updated = BillingState(
            user_id=user_id,
            subscription_state=current.subscription_state,
            grace_started_at=current.grace_started_at,
            locked_at=current.locked_at,
            last_payment_failed_at=current.last_payment_failed_at,
            grace_cycles=current.grace_cycles,
            credits_remaining=credits,
            last_refill_date=refill_date or current.last_refill_date,
        )
        
        self._billing_states[user_id] = updated
        return updated
    
    def increment_grace_cycles(self, user_id: UUID) -> int:
        """
        Increment grace cycle count.
        
        Args:
            user_id: User ID
            
        Returns:
            New grace cycle count
        """
        current = self.get_billing_state(user_id)
        if not current:
            return 0
        
        new_cycles = current.grace_cycles + 1
        
        updated = BillingState(
            user_id=user_id,
            subscription_state=current.subscription_state,
            grace_started_at=current.grace_started_at,
            locked_at=current.locked_at,
            last_payment_failed_at=current.last_payment_failed_at,
            grace_cycles=new_cycles,
            credits_remaining=current.credits_remaining,
            last_refill_date=current.last_refill_date,
        )
        
        self._billing_states[user_id] = updated
        return new_cycles
    
    # Testing support
    
    def clear_all(self):
        """Clear all data (for testing)."""
        self._billing_states.clear()

"""
Credit refill logic - Milestone 1.

Handles credit allocation based on subscription events.
"""
from datetime import date, datetime
from uuid import UUID

from api.billing.models import BillingFact, StripeEventType
from api.entitlements.models import PlanId, SubscriptionState
from api.persistence.billing_repo import BillingRepository


# Credit allocation by plan (Track 22 V2 rates: 12 credits/min STT, 2 credits/LLM query)
# Derivation: FREE=240 (20 min/mo), STUDENT=2745 (229 min/mo),
#             PROFESSIONAL=5796 (483 min/mo), POWER=23232 (1936 min/mo)
PLAN_CREDITS = {
    PlanId.FREE: 240,
    PlanId.STUDENT: 2745,
    PlanId.PROFESSIONAL: 5796,
    PlanId.POWER: 23232,
    PlanId.POWER_UNLIMITED: 23232,
}


class CreditRefillService:
    """Handles credit refills based on billing events."""
    
    def __init__(self, billing_repo: BillingRepository):
        self.billing_repo = billing_repo
    
    def should_refill(
        self,
        fact: BillingFact,
        current_state: SubscriptionState,
    ) -> bool:
        """
        Determine if credits should be refilled.
        
        Event → Credits mapping:
        - Subscription created → Full refill
        - Billing cycle renewal (payment succeeded) → Full refill
        - Upgrade → Pro-rated (not implemented in V1)
        - Downgrade → No refill
        - Grace → No refill
        - Locked → No refill
        
        Args:
            fact: Billing fact from Stripe
            current_state: Current subscription state
            
        Returns:
            True if should refill
        """
        # No refill if in GRACE or LOCKED
        if current_state in [SubscriptionState.GRACE, SubscriptionState.LOCKED]:
            return False
        
        # Refill on subscription created
        if fact.event_type == StripeEventType.CUSTOMER_SUBSCRIPTION_CREATED:
            return True
        
        # Refill on successful payment (renewal)
        if fact.event_type == StripeEventType.INVOICE_PAYMENT_SUCCEEDED:
            return True
        
        return False
    
    def calculate_refill_amount(
        self,
        plan_id: PlanId,
        is_upgrade: bool = False,
        is_new_subscription: bool = False,
    ) -> int:
        """
        Calculate credit refill amount.
        
        Args:
            plan_id: Plan ID
            is_upgrade: Is this an upgrade (pro-rated in production)
            is_new_subscription: Is this a new subscription
            
        Returns:
            Credit amount
        """
        base_credits = PLAN_CREDITS.get(plan_id, 0)
        
        # V1: Simple full refill
        # Production: Pro-rate for upgrades
        return base_credits
    
    def execute_refill(
        self,
        user_id: UUID,
        plan_id: PlanId,
        is_new_subscription: bool = False,
    ) -> int:
        """
        Execute credit refill.
        
        Args:
            user_id: User ID
            plan_id: Plan ID
            is_new_subscription: Is this a new subscription
            
        Returns:
            New credit balance
        """
        credits = self.calculate_refill_amount(
            plan_id=plan_id,
            is_new_subscription=is_new_subscription,
        )
        
        # Update billing state
        self.billing_repo.update_credits(
            user_id=user_id,
            credits=credits,
            refill_date=date.today(),
        )
        
        return credits

"""
Checkout flow - Milestone 1.

Handles Stripe checkout session creation.
"""
from uuid import UUID
from typing import Optional

from api.billing.stripe_client import StripeClient
from api.billing.models import CheckoutSession, StripeCustomer
from api.entitlements.models import PlanId
from api.persistence.stripe_repo import StripeRepository


# Stripe price IDs (configured in Stripe dashboard)
PLAN_PRICE_IDS = {
    PlanId.STUDENT: "price_student",
    PlanId.PROFESSIONAL: "price_professional",
    PlanId.POWER: "price_power",
}


class CheckoutService:
    """Handles Stripe checkout session creation."""
    
    def __init__(
        self,
        stripe_client: StripeClient,
        stripe_repo: StripeRepository,
    ):
        self.stripe_client = stripe_client
        self.stripe_repo = stripe_repo
    
    def create_checkout_session(
        self,
        user_id: UUID,
        email: str,
        plan_id: PlanId,
        success_url: str,
        cancel_url: str,
    ) -> CheckoutSession:
        """
        Create Stripe checkout session.
        
        Flow:
        1. Ensure Stripe customer exists
        2. Create checkout session
        3. Return redirect URL
        
        NOTE: Do NOT activate subscription here.
        Webhook decides state after payment succeeds.
        
        Args:
            user_id: User ID
            email: User email
            plan_id: Plan to subscribe to
            success_url: Redirect URL on success
            cancel_url: Redirect URL on cancel
            
        Returns:
            CheckoutSession with redirect URL
        """
        # Get or create Stripe customer
        customer = self.stripe_repo.get_customer_by_user_id(user_id)
        
        if not customer:
            # Create new Stripe customer
            stripe_customer_id = self.stripe_client.create_customer(
                email=email,
                metadata={"user_id": str(user_id)},
            )
            
            customer = StripeCustomer(
                user_id=user_id,
                stripe_customer_id=stripe_customer_id,
                created_at=datetime.now(),
            )
            
            self.stripe_repo.save_customer(customer)
        
        # Get price ID for plan
        price_id = PLAN_PRICE_IDS.get(plan_id)
        if not price_id:
            raise ValueError(f"No price configured for plan: {plan_id}")
        
        # Create checkout session
        session = self.stripe_client.create_checkout_session(
            customer_id=customer.stripe_customer_id,
            price_id=price_id,
            success_url=success_url,
            cancel_url=cancel_url,
            metadata={
                "user_id": str(user_id),
                "plan_id": plan_id.value,
            },
        )
        
        return session


from datetime import datetime

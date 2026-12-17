"""Billing service — Track 12 Phase 12.0 (Stripe-free).

Coordinates billing operations without Stripe. Payments handled via
RevenueCat + Apple IAP / Google Play (see /billing/verify-purchase).
"""
from datetime import datetime
from uuid import UUID
from typing import Optional, Protocol

from api.billing.credits import CreditRefillService
from api.billing.state_mapper import StateMapper
from api.billing.models import BillingFact, StripeEventType
from api.entitlements.models import PlanId, SubscriptionState
from api.jobs.contracts import ReasonCode
from api.persistence.billing_repo import BillingRepository


# Protocol for orchestrator (duck typing for testing)
class BillingOrchestrator(Protocol):
    """Protocol for billing orchestrator."""
    def enforce_billing_state(
        self,
        user_id: UUID,
        target_state: SubscriptionState,
        reason: "ReasonCode",
    ) -> None:
        """Enforce billing state."""
        ...


class BillingService:
    """
    Billing service — Stripe-free (Track 12).

    Responsibilities:
    - Coordinate state transitions with Slice 11
    - Execute credit refills
    - Report billing status
    """

    def __init__(
        self,
        billing_repo: BillingRepository,
        orchestrator: BillingOrchestrator,
    ):
        self.billing_repo = billing_repo
        self.orchestrator = orchestrator
        self.credits = CreditRefillService(billing_repo)
    
    def create_checkout_session(self, *args, **kwargs):  # type: ignore[override]
        """Removed — Track 12 Phase 12.0. Use RevenueCat in-app purchase flow."""
        raise NotImplementedError(
            "Stripe checkout removed. Use /billing/verify-purchase with RevenueCat receipt."
        )

    def process_webhook_event(self, stripe_event: dict) -> bool:  # type: ignore[override]
        """Removed — Track 12 Phase 12.0. Stripe webhooks no longer processed.

        RevenueCat server-to-server notifications are handled via
        /billing/verify-purchase (platform_adapter).
        """
        raise NotImplementedError(
            "Stripe webhook processing removed. Use RevenueCat /billing/verify-purchase."
        )

    def _is_grace_abuse(self, user_id: UUID) -> bool:
        """
        Check if user is abusing grace period.
        
        Pattern: GRACE -> ACTIVE -> GRACE -> ACTIVE -> GRACE = LOCKED
        
        Args:
            user_id: User ID
            
        Returns:
            True if grace abuse detected
        """
        billing_state = self.billing_repo.get_billing_state(user_id)
        
        if not billing_state:
            return False
        
        # If grace_cycles >= 3, it's abuse
        return billing_state.grace_cycles >= 3
    
    def get_billing_status(self, user_id: UUID) -> dict:
        """
        Get user billing status.
        
        Args:
            user_id: User ID
            
        Returns:
            Billing status dict
        """
        billing_state = self.billing_repo.get_billing_state(user_id)
        
        if not billing_state:
            return {
                "state": "unknown",
                "credits_remaining": 0,
            }
        
        return {
            "state": billing_state.subscription_state.value,
            "credits_remaining": billing_state.credits_remaining,
            "grace_cycles": billing_state.grace_cycles,
            "last_refill_date": billing_state.last_refill_date.isoformat() if billing_state.last_refill_date else None,
        }

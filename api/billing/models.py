"""
Billing domain models for Milestone 1 - Stripe Integration.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Optional
from uuid import UUID
from enum import Enum

from api.entitlements.models import PlanId, SubscriptionState


class StripeEventType(Enum):
    """Stripe webhook event types."""
    INVOICE_PAYMENT_SUCCEEDED = "invoice.payment_succeeded"
    INVOICE_PAYMENT_FAILED = "invoice.payment_failed"
    CUSTOMER_SUBSCRIPTION_CREATED = "customer.subscription.created"
    CUSTOMER_SUBSCRIPTION_UPDATED = "customer.subscription.updated"
    CUSTOMER_SUBSCRIPTION_DELETED = "customer.subscription.deleted"
    CHARGE_DISPUTE_CREATED = "charge.dispute.created"
    PAYMENT_INTENT_PAYMENT_FAILED = "payment_intent.payment_failed"


@dataclass(frozen=True)
class StripeSubscription:
    """Stripe subscription data."""
    id: UUID
    user_id: UUID
    stripe_subscription_id: str
    plan_id: PlanId
    status: str
    current_period_start: Optional[datetime]
    current_period_end: Optional[datetime]
    cancel_at_period_end: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class BillingState:
    """User billing state (integrates with Slice 11)."""
    user_id: UUID
    subscription_state: SubscriptionState
    grace_started_at: Optional[datetime]
    locked_at: Optional[datetime]
    last_payment_failed_at: Optional[datetime]
    grace_cycles: int
    credits_remaining: int
    last_refill_date: Optional[datetime]


@dataclass(frozen=True)
class BillingFact:
    """
    Normalized billing fact from Stripe webhook.
    
    This is what Stripe REPORTS (fact), not what we DO (command).
    Slice 11 orchestrator decides the action based on this fact.
    """
    event_id: str
    event_type: StripeEventType
    user_id: UUID
    stripe_subscription_id: Optional[str]
    payment_succeeded: bool
    subscription_status: Optional[str]
    plan_id: Optional[PlanId]
    is_dispute: bool
    timestamp: datetime

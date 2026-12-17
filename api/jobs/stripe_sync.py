"""
Stripe Sync Jobs - Webhook Processing & Payment Reconciliation.

Responsibilities:
- Process Stripe webhook events → billing facts → state transitions
- Reconcile payment status with subscription state
- Handle payment recovery flows
- Detect and resolve billing conflicts

FROZEN DESIGN: Stripe can REPORT billing facts, but CANNOT mutate state directly.
All state mutations go through orchestrator.

FROZEN RULES:
- Stripe webhooks are billing FACTS, not commands
- Orchestrator decides state transitions based on facts
- Payment failures → GRACE transition (not direct DOWNGRADED)
- Successful payments → ACTIVE transition
- Chargebacks → LOCKED transition (abuse prevention)
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, List, Dict, Any
from uuid import UUID
from enum import Enum

from api.entitlements.models import SubscriptionState, PlanId
from api.jobs.contracts import (
    ReasonCode,
    Actor,
    JobExecutionContext,
    JobResult,
    JobFailure,
)
from api.jobs.orchestrator import StateTransitionOrchestrator



# =============================================================================
# Stripe Event Types
# =============================================================================

class StripeEventType(Enum):
    """Stripe webhook event types we process."""
    PAYMENT_SUCCEEDED = "payment_intent.succeeded"
    PAYMENT_FAILED = "payment_intent.payment_failed"
    SUBSCRIPTION_UPDATED = "customer.subscription.updated"
    SUBSCRIPTION_DELETED = "customer.subscription.deleted"
    INVOICE_PAID = "invoice.paid"
    INVOICE_PAYMENT_FAILED = "invoice.payment_failed"
    CHARGE_REFUNDED = "charge.refunded"
    CHARGE_DISPUTE_CREATED = "charge.dispute.created"


# =============================================================================
# Webhook Processor Job
# =============================================================================

@dataclass(frozen=True)
class WebhookProcessorResult(JobResult):
    """Result of webhook processing."""
    events_processed: int
    events_succeeded: int
    events_failed: int
    state_transitions: int
    failures: List[JobFailure] = field(default_factory=list)

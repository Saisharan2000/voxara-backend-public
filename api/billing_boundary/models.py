"""
Slice 12 — Frozen Data Contracts

These models represent the immutable boundary between Stripe and our system.

🔒 FROZEN — No changes allowed without formal unfreeze process.

Authority:
- StripeEvent: Raw input from Stripe (immutable)
- BillingFact: Normalized output to Slice 11 (append-only)
- BillingFactType: Canonical event taxonomy (frozen)

Safety Rules:
- Immutable after creation
- Deterministic
- Append-only
- Auditable
- No business logic
"""

from datetime import datetime
from enum import Enum
from typing import Any, Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class BillingFactType(str, Enum):
    """
    🔒 FROZEN TAXONOMY
    
    Canonical set of billing facts that can enter the system.
    
    These represent what happened, not what to do.
    
    No interpretation. Just classification.
    """
    
    # Payment Events
    PAYMENT_SUCCEEDED = "PAYMENT_SUCCEEDED"
    PAYMENT_FAILED = "PAYMENT_FAILED"
    
    # Subscription Lifecycle
    SUBSCRIPTION_CREATED = "SUBSCRIPTION_CREATED"
    SUBSCRIPTION_RENEWED = "SUBSCRIPTION_RENEWED"
    SUBSCRIPTION_CANCELED = "SUBSCRIPTION_CANCELED"
    SUBSCRIPTION_PAUSED = "SUBSCRIPTION_PAUSED"
    SUBSCRIPTION_RESUMED = "SUBSCRIPTION_RESUMED"
    SUBSCRIPTION_PAST_DUE = "SUBSCRIPTION_PAST_DUE"
    SUBSCRIPTION_REACTIVATED = "SUBSCRIPTION_REACTIVATED"
    
    # Disputes & Chargebacks
    DISPUTE_OPENED = "DISPUTE_OPENED"
    DISPUTE_WON = "DISPUTE_WON"
    DISPUTE_LOST = "DISPUTE_LOST"
    CHARGEBACK = "CHARGEBACK"
    
    # Refunds
    REFUND_ISSUED = "REFUND_ISSUED"
    
    # Payment Methods
    PAYMENT_METHOD_UPDATED = "PAYMENT_METHOD_UPDATED"
    
    # Invoices
    INVOICE_UPCOMING = "INVOICE_UPCOMING"
    INVOICE_FINALIZED = "INVOICE_FINALIZED"
    
    # Fallback
    UNCLASSIFIED_EVENT = "UNCLASSIFIED_EVENT"


class StripeEvent(BaseModel):
    """
    🔒 FROZEN — Raw Stripe Webhook Boundary Input
    
    Represents the raw webhook envelope as received from Stripe.
    
    Rules:
    - Immutable after creation
    - Stored for audit trail
    - Never mutated
    - Never interpreted by Slice 12
    
    Authority: READ-ONLY
    """
    
    event_id: str = Field(
        ...,
        description="Stripe event ID (e.g., evt_1234567890)"
    )
    
    event_type: str = Field(
        ...,
        description="Stripe event type (e.g., invoice.payment_succeeded)"
    )
    
    stripe_object_id: str = Field(
        ...,
        description="ID of the Stripe object that triggered the event"
    )
    
    payload: dict[str, Any] = Field(
        ...,
        description="Full raw Stripe event payload (JSON)"
    )
    
    received_at: datetime = Field(
        default_factory=datetime.utcnow,
        description="When this webhook was received by our system"
    )
    
    livemode: bool = Field(
        ...,
        description="Whether this event came from Stripe production or test mode"
    )
    
    class Config:
        frozen = True  # Immutable


class BillingFact(BaseModel):
    """
    🔒 FROZEN — Normalized Billing Fact Output
    
    This is the ONLY thing Slice 12 emits.
    
    A fact is:
    - "Something happened"
    
    NOT:
    - "Do this"
    - "Change that"
    - "Enforce this"
    
    Rules:
    - Immutable
    - Append-only
    - Auditable
    - Deterministic
    - No side effects
    
    Authority: WRITE-ONCE, READ-MANY
    """
    
    fact_id: UUID = Field(
        default_factory=uuid4,
        description="Unique identifier for this fact"
    )
    
    user_id: UUID = Field(
        ...,
        description="User this fact applies to"
    )
    
    fact_type: BillingFactType = Field(
        ...,
        description="Type of billing fact"
    )
    
    source: str = Field(
        default="STRIPE",
        description="Always STRIPE for Slice 12"
    )
    
    external_event_id: str = Field(
        ...,
        description="Original Stripe event ID for idempotency"
    )
    
    external_object_id: str = Field(
        ...,
        description="Stripe object ID (subscription, invoice, charge, etc.)"
    )
    
    occurred_at: datetime = Field(
        ...,
        description="When this event occurred (from Stripe's perspective)"
    )
    
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Additional context (amounts, currency, plan details, etc.)"
    )
    
    class Config:
        frozen = True  # Immutable


class StripeEventProcessingResult(BaseModel):
    """
    🔒 FROZEN — Webhook Processing Result
    
    Represents the outcome of processing a Stripe webhook.
    
    Used for:
    - HTTP response decision
    - Observability
    - Debugging
    - Auditing
    
    Authority: OUTPUT-ONLY
    """
    
    accepted: bool = Field(
        ...,
        description="Whether the webhook was successfully processed"
    )
    
    deduplicated: bool = Field(
        default=False,
        description="Whether this was a duplicate event (noop)"
    )
    
    facts_emitted: list[BillingFact] = Field(
        default_factory=list,
        description="Normalized facts produced from this event"
    )
    
    error: Optional[str] = Field(
        default=None,
        description="Error message if processing failed"
    )
    
    event_id: Optional[str] = Field(
        default=None,
        description="Stripe event ID that was processed"
    )
    
    processing_time_ms: Optional[float] = Field(
        default=None,
        description="How long processing took (for observability)"
    )


# Freeze Validation
assert BillingFactType.PAYMENT_SUCCEEDED.value == "PAYMENT_SUCCEEDED"
assert BillingFactType.SUBSCRIPTION_CANCELED.value == "SUBSCRIPTION_CANCELED"
assert BillingFactType.DISPUTE_OPENED.value == "DISPUTE_OPENED"

# Ensure immutability
assert StripeEvent.Config.frozen is True
assert BillingFact.Config.frozen is True

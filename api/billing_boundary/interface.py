"""
Slice 12 — Frozen Protocol Interfaces

These protocols define the contract for Stripe webhook processing.

🔒 FROZEN — No behavioral changes allowed without formal unfreeze.

Protocols:
- StripeWebhookVerifier: Signature & replay verification
- StripeEventDeduplicator: Duplicate event detection
- StripeEventNormalizer: Stripe events → BillingFacts
- StripeWebhookHandler: End-to-end webhook processing

Safety Guarantees:
- Stateless
- Deterministic
- Idempotent
- No side effects
- No business logic
- No DB mutations
"""

from abc import abstractmethod
from typing import Protocol

from .models import (
    BillingFact,
    StripeEvent,
    StripeEventProcessingResult,
)


class StripeWebhookVerifier(Protocol):
    """
    🔒 FROZEN — Webhook Signature Verification Protocol
    
    Responsibilities:
    - Verify Stripe webhook signature
    - Enforce timestamp window (prevent replay attacks)
    - Reject forged payloads
    
    Must NOT:
    ❌ Parse payload
    ❌ Store events
    ❌ Mutate state
    
    Safety:
    - Deterministic
    - Side-effect free
    - Cryptographically secure
    """
    
    @abstractmethod
    def verify_signature(
        self,
        headers: dict[str, str],
        payload: bytes,
    ) -> bool:
        """
        Verify that a webhook request genuinely came from Stripe.
        
        Args:
            headers: HTTP request headers (must contain Stripe-Signature)
            payload: Raw request body (bytes, not parsed JSON)
        
        Returns:
            True if signature valid and timestamp within window
            False otherwise
        
        Rules:
        - Must use constant-time comparison
        - Must enforce timestamp tolerance
        - Must validate signature format
        - Must never raise exceptions
        """
        ...


class StripeEventDeduplicator(Protocol):
    """
    🔒 FROZEN — Event Deduplication Protocol
    
    Stripe retries webhooks aggressively.
    
    This protocol ensures each event_id is processed exactly once.
    
    Responsibilities:
    - Detect duplicate events
    - Track processed event IDs
    - Prevent double-processing
    
    Must NOT:
    ❌ Normalize events
    ❌ Emit facts
    ❌ Interpret payloads
    
    Safety:
    - Idempotent
    - Atomic check-and-set
    - Race-condition safe
    """
    
    @abstractmethod
    def is_duplicate(self, event_id: str) -> bool:
        """
        Check if this Stripe event has already been processed.
        
        Args:
            event_id: Stripe event ID (e.g., evt_1234567890)
        
        Returns:
            True if already seen
            False if new
        
        Rules:
        - Must be atomic
        - Must handle concurrent requests
        - Must never return false positives
        - Can return false negatives (idempotency handles this)
        """
        ...
    
    @abstractmethod
    def mark_processed(self, event_id: str) -> None:
        """
        Mark this event as processed to prevent future duplicates.
        
        Args:
            event_id: Stripe event ID
        
        Rules:
        - Must be atomic
        - Must be durable
        - Must never fail silently
        - Should include timestamp for TTL expiry
        """
        ...


class StripeEventNormalizer(Protocol):
    """
    🔒 FROZEN — Event Normalization Protocol
    
    Converts Stripe's event model → our canonical BillingFact model.
    
    Responsibilities:
    - Map Stripe event types to BillingFactType
    - Extract user_id from Stripe metadata
    - Extract relevant metadata
    - Handle unknown event types gracefully
    
    Must NOT:
    ❌ Change state
    ❌ Deduct credits
    ❌ Update plans
    ❌ Lock users
    ❌ Call core slices
    ❌ Make DB writes
    
    Safety:
    - Pure function
    - Deterministic
    - Stateless
    - No side effects
    """
    
    @abstractmethod
    def normalize(self, event: StripeEvent) -> list[BillingFact]:
        """
        Convert a Stripe event into zero or more BillingFacts.
        
        Args:
            event: Verified, deduplicated Stripe event
        
        Returns:
            List of normalized facts (may be empty for ignored events)
        
        Rules:
        - Must be deterministic (same input → same output)
        - Must handle unknown event types → UNCLASSIFIED_EVENT
        - Must extract user_id from metadata
        - Must preserve occurred_at from Stripe
        - Must include relevant metadata
        - Must never mutate input
        - Must never fail (return UNCLASSIFIED_EVENT on error)
        
        Examples:
        - invoice.payment_succeeded → [PAYMENT_SUCCEEDED]
        - customer.subscription.updated → [SUBSCRIPTION_RENEWED or PLAN_CHANGED]
        - charge.dispute.created → [DISPUTE_OPENED]
        - unknown_event → [UNCLASSIFIED_EVENT]
        """
        ...


class StripeWebhookHandler(Protocol):
    """
    🔒 FROZEN — End-to-End Webhook Processing Protocol
    
    Orchestrates the full webhook pipeline:
    1. Verify signature
    2. Deduplicate
    3. Parse into StripeEvent
    4. Normalize into BillingFacts
    5. Return result
    
    This is the ONLY entry point for Stripe webhooks.
    
    Responsibilities:
    - Coordinate verifier, deduplicator, normalizer
    - Handle errors gracefully
    - Return appropriate HTTP semantics
    - Provide observability data
    
    Must NOT:
    ❌ Emit facts to downstream systems (that's Slice 11's job)
    ❌ Update entitlements
    ❌ Change user state
    ❌ Call core slices
    
    Safety:
    - Idempotent (safe to retry)
    - Deterministic (same event → same result)
    - Isolated (no cross-slice calls)
    """
    
    @abstractmethod
    def handle_webhook(
        self,
        headers: dict[str, str],
        payload: bytes,
    ) -> StripeEventProcessingResult:
        """
        Process a Stripe webhook end-to-end.
        
        Args:
            headers: HTTP request headers
            payload: Raw request body
        
        Returns:
            Processing result with success status and emitted facts
        
        Pipeline:
        1. Verify signature → reject if invalid
        2. Parse JSON → reject if malformed
        3. Check deduplication → noop if duplicate
        4. Normalize → BillingFacts
        5. Return result
        
        HTTP Semantics:
        - accepted=False, error="Invalid signature" → 401
        - accepted=False, error="Malformed payload" → 400
        - accepted=True, deduplicated=True → 200 (noop)
        - accepted=True, deduplicated=False → 200 (processed)
        - accepted=False, error="Internal error" → 500
        
        Rules:
        - Must be idempotent
        - Must handle duplicates gracefully
        - Must never throw exceptions to caller
        - Must log all events for audit
        - Must measure processing time
        - Must not block on downstream systems
        """
        ...


# Type validation (compile-time check)
def _validate_protocols() -> None:
    """Ensure protocols are correctly defined."""
    
    # These should all be Protocol types
    assert hasattr(StripeWebhookVerifier, "__abstractmethods__")
    assert hasattr(StripeEventDeduplicator, "__abstractmethods__")
    assert hasattr(StripeEventNormalizer, "__abstractmethods__")
    assert hasattr(StripeWebhookHandler, "__abstractmethods__")
    
    # Verify method signatures exist
    assert "verify_signature" in StripeWebhookVerifier.__abstractmethods__
    assert "is_duplicate" in StripeEventDeduplicator.__abstractmethods__
    assert "mark_processed" in StripeEventDeduplicator.__abstractmethods__
    assert "normalize" in StripeEventNormalizer.__abstractmethods__
    assert "handle_webhook" in StripeWebhookHandler.__abstractmethods__

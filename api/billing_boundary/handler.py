"""
Slice 12 — Webhook Handler Implementation

Implements StripeWebhookHandler protocol.

Orchestrates the full webhook processing pipeline:
1. Verify signature
2. Deduplicate
3. Parse into StripeEvent
4. Normalize into BillingFacts
5. Return result

Responsibilities:
- Coordinate verifier, deduplicator, normalizer
- Handle errors gracefully
- Provide HTTP semantics
- Measure performance
- Enable observability

Safety:
- Idempotent (safe to retry)
- Deterministic (same event → same result)
- Isolated (no cross-slice calls)
- Never raises to caller
"""

import json
import logging
import time
from datetime import datetime
from typing import Optional

from .interface import (
    StripeEventDeduplicator,
    StripeEventNormalizer,
    StripeWebhookHandler,
    StripeWebhookVerifier,
)
from .models import (
    StripeEvent,
    StripeEventProcessingResult,
)


logger = logging.getLogger(__name__)


class StripeWebhookHandlerImpl(StripeWebhookHandler):
    """
    Production webhook handler.
    
    Orchestrates verify → deduplicate → normalize pipeline.
    
    Design:
    - Fail fast (reject invalid webhooks early)
    - Graceful degradation (log errors, return structured result)
    - Observability first (measure everything)
    - Never raise to caller (always return StripeEventProcessingResult)
    """
    
    def __init__(
        self,
        verifier: StripeWebhookVerifier,
        deduplicator: StripeEventDeduplicator,
        normalizer: StripeEventNormalizer,
    ):
        """
        Initialize handler with dependencies.
        
        Args:
            verifier: Signature verification implementation
            deduplicator: Event deduplication implementation
            normalizer: Event normalization implementation
        """
        self._verifier = verifier
        self._deduplicator = deduplicator
        self._normalizer = normalizer
    
    def handle_webhook(
        self,
        headers: dict[str, str],
        payload: bytes,
    ) -> StripeEventProcessingResult:
        """
        Process Stripe webhook end-to-end.
        
        Pipeline:
        1. Verify signature → 401 if invalid
        2. Parse JSON → 400 if malformed
        3. Check deduplication → 200 (noop) if duplicate
        4. Normalize → BillingFacts
        5. Return result
        
        Never raises. Always returns result.
        
        Args:
            headers: HTTP request headers
            payload: Raw request body (bytes)
        
        Returns:
            Processing result with success status and emitted facts
        """
        start_time = time.time()
        
        try:
            # Phase 1: Verify signature
            if not self._verifier.verify_signature(headers, payload):
                logger.warning("Stripe webhook signature verification failed")
                return StripeEventProcessingResult(
                    accepted=False,
                    deduplicated=False,
                    facts_emitted=[],
                    error="Invalid signature",
                    processing_time_ms=self._elapsed_ms(start_time),
                )
            
            # Phase 2: Parse JSON payload
            stripe_event = self._parse_payload(payload)
            if not stripe_event:
                logger.error("Failed to parse Stripe webhook payload")
                return StripeEventProcessingResult(
                    accepted=False,
                    deduplicated=False,
                    facts_emitted=[],
                    error="Malformed payload",
                    processing_time_ms=self._elapsed_ms(start_time),
                )
            
            # Phase 3: Check deduplication
            if self._deduplicator.is_duplicate(stripe_event.event_id):
                logger.info(
                    f"Duplicate Stripe event (noop): {stripe_event.event_id}",
                    extra={"event_id": stripe_event.event_id},
                )
                return StripeEventProcessingResult(
                    accepted=True,
                    deduplicated=True,
                    facts_emitted=[],
                    error=None,
                    event_id=stripe_event.event_id,
                    processing_time_ms=self._elapsed_ms(start_time),
                )
            
            # Phase 4: Normalize into BillingFacts
            facts = self._normalizer.normalize(stripe_event)
            
            # Phase 5: Mark as processed (after normalization succeeds)
            self._deduplicator.mark_processed(stripe_event.event_id)
            
            # Log success
            logger.info(
                f"Processed Stripe event: {stripe_event.event_id}",
                extra={
                    "event_id": stripe_event.event_id,
                    "event_type": stripe_event.event_type,
                    "facts_emitted": len(facts),
                },
            )
            
            # Return success
            return StripeEventProcessingResult(
                accepted=True,
                deduplicated=False,
                facts_emitted=facts,
                error=None,
                event_id=stripe_event.event_id,
                processing_time_ms=self._elapsed_ms(start_time),
            )
        
        except Exception as e:
            # Ultimate safety net: catch all unexpected errors
            logger.exception("Unexpected error processing Stripe webhook")
            return StripeEventProcessingResult(
                accepted=False,
                deduplicated=False,
                facts_emitted=[],
                error=f"Internal error: {str(e)}",
                processing_time_ms=self._elapsed_ms(start_time),
            )
    
    def _parse_payload(self, payload: bytes) -> Optional[StripeEvent]:
        """
        Parse raw webhook payload into StripeEvent.
        
        Args:
            payload: Raw JSON bytes
        
        Returns:
            StripeEvent if valid, None otherwise
        """
        try:
            # Parse JSON
            data = json.loads(payload)
            
            # Extract required fields
            event_id = data.get("id")
            event_type = data.get("type")
            livemode = data.get("livemode", False)
            
            # Validate required fields
            if not event_id or not event_type:
                logger.error("Missing required fields in Stripe webhook")
                return None
            
            # Extract object ID
            stripe_object = data.get("data", {}).get("object", {})
            stripe_object_id = stripe_object.get("id", "unknown")
            
            # Build StripeEvent
            stripe_event = StripeEvent(
                event_id=event_id,
                event_type=event_type,
                stripe_object_id=stripe_object_id,
                payload=data,
                received_at=datetime.utcnow(),
                livemode=livemode,
            )
            
            return stripe_event
        
        except (json.JSONDecodeError, KeyError, ValueError, TypeError) as e:
            logger.error(f"Error parsing Stripe webhook payload: {e}")
            return None
    
    def _elapsed_ms(self, start_time: float) -> float:
        """Calculate elapsed time in milliseconds."""
        return (time.time() - start_time) * 1000


class MockWebhookHandler(StripeWebhookHandler):
    """
    Test-only handler that accepts all webhooks.
    
    ⚠️ NEVER USE IN PRODUCTION
    
    Always returns success with empty facts.
    Useful for testing webhook endpoint without processing.
    """
    
    def handle_webhook(
        self,
        headers: dict[str, str],
        payload: bytes,
    ) -> StripeEventProcessingResult:
        """Accept all webhooks (test mode)."""
        try:
            data = json.loads(payload)
            event_id = data.get("id", "mock_event")
        except Exception:
            event_id = "mock_event"
        
        return StripeEventProcessingResult(
            accepted=True,
            deduplicated=False,
            facts_emitted=[],
            error=None,
            event_id=event_id,
            processing_time_ms=0.1,
        )

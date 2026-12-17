"""
Slice 12 — Stripe Webhook Endpoint

FastAPI endpoint for receiving Stripe webhooks.

Routes:
- POST /webhooks/stripe

Responsibilities:
- Receive webhook HTTP POST
- Extract headers and body
- Delegate to StripeWebhookHandler
- Return appropriate HTTP status

NOT Responsible For:
- Signature verification (done by handler)
- Event normalization (done by handler)
- Business logic (done by Slice 11)
"""

import logging
from fastapi import APIRouter, Header, Request, Response, status
from typing import Optional

from .handler import StripeWebhookHandlerImpl
from .deduplicator import InMemoryEventDeduplicator
from .normalizer import StripeEventNormalizerImpl
from .verifier import StripeSignatureVerifier
from .models import StripeEventProcessingResult
# Phase 12.0: config.py (StripeConfig) removed — Stripe billing decommissioned.


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["billing"])


# Hardcoded defaults (Stripe webhook endpoint is decommissioned — Phase 12.0)
_verifier = StripeSignatureVerifier(
    webhook_secret="whsec_test_secret_replace_in_production",
    timestamp_tolerance_seconds=300,
)
_deduplicator = InMemoryEventDeduplicator(ttl_hours=72)
_normalizer = StripeEventNormalizerImpl()
_handler = StripeWebhookHandlerImpl(
    verifier=_verifier,
    deduplicator=_deduplicator,
    normalizer=_normalizer,
)


@router.post(
    "/stripe",
    status_code=status.HTTP_200_OK,
    summary="Stripe Webhook Endpoint",
    description="""
    Receives webhook events from Stripe.
    
    This is the ONLY entry point for Stripe billing events.
    
    Pipeline:
    1. Verify signature
    2. Deduplicate
    3. Normalize to BillingFacts
    4. Return result
    
    HTTP Response Codes:
    - 200: Success (processed or deduplicated)
    - 401: Invalid signature
    - 400: Malformed payload
    - 500: Internal error (Stripe will retry)
    """,
)
async def stripe_webhook_endpoint(
    request: Request,
    response: Response,
    stripe_signature: Optional[str] = Header(None, alias="Stripe-Signature"),
):
    """
    Handle Stripe webhook.
    
    Args:
        request: FastAPI request object
        response: FastAPI response object
        stripe_signature: Stripe-Signature header
    
    Returns:
        JSON with processing result
    """
    try:
        # Read raw body (must be bytes for signature verification)
        body = await request.body()
        
        # Build headers dict
        headers = dict(request.headers)
        
        # Process webhook
        result: StripeEventProcessingResult = _handler.handle_webhook(
            headers=headers,
            payload=body,
        )
        
        # Set HTTP status based on result
        if not result.accepted:
            if result.error == "Invalid signature":
                response.status_code = status.HTTP_401_UNAUTHORIZED
            elif result.error == "Malformed payload":
                response.status_code = status.HTTP_400_BAD_REQUEST
            else:
                response.status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        
        # Log result
        logger.info(
            f"Stripe webhook processed: accepted={result.accepted}, "
            f"deduplicated={result.deduplicated}, "
            f"facts={len(result.facts_emitted)}, "
            f"time={result.processing_time_ms:.2f}ms",
            extra={
                "event_id": result.event_id,
                "accepted": result.accepted,
                "deduplicated": result.deduplicated,
                "facts_count": len(result.facts_emitted),
                "processing_time_ms": result.processing_time_ms,
                "error": result.error,
            },
        )
        
        # Return result
        return {
            "accepted": result.accepted,
            "deduplicated": result.deduplicated,
            "facts_emitted": len(result.facts_emitted),
            "event_id": result.event_id,
            "processing_time_ms": result.processing_time_ms,
            "error": result.error,
        }
    
    except Exception as e:
        logger.exception("Unexpected error in Stripe webhook endpoint")
        response.status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        return {
            "accepted": False,
            "error": "Internal server error",
        }


@router.get(
    "/stripe/health",
    summary="Webhook Health Check",
    description="Check if webhook endpoint is operational",
)
async def webhook_health_check():
    """
    Health check for webhook endpoint.
    
    Returns:
        Status information
    """
    # Get deduplicator stats if available
    stats = {}
    if hasattr(_deduplicator, "get_stats"):
        stats = _deduplicator.get_stats()
    
    return {
        "status": "operational",
        "service": "stripe_webhooks",
        "deduplication": stats,
    }

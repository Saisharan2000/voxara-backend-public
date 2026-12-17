"""
Stripe webhook handler - Milestone 1.

Handles incoming Stripe webhook events with safety pipeline.
"""
import logging
from typing import Optional

from api.billing.stripe_client import StripeClient
from api.billing.service import BillingService


logger = logging.getLogger(__name__)


class StripeWebhookHandler:
    """
    Stripe webhook handler with safety pipeline.
    
    Pipeline:
    1. HTTP request → Signature verification
    2. Deduplication check
    3. Normalization (Stripe event → BillingFact)
    4. Slice 11 enforcer
    5. 200 OK
    
    Safety requirements:
    - NEVER throw (always return HTTP 200)
    - NEVER double-process (deduplication)
    - NEVER crash on malformed data
    - NEVER trust Stripe blindly (signature verification)
    """
    
    def __init__(
        self,
        stripe_client: StripeClient,
        billing_service: BillingService,
    ):
        self.stripe_client = stripe_client
        self.billing_service = billing_service
    
    def handle_webhook(
        self,
        payload: bytes,
        signature: str,
    ) -> tuple[int, dict]:
        """
        Handle Stripe webhook.
        
        Args:
            payload: Raw webhook payload
            signature: Stripe signature header
            
        Returns:
            Tuple of (status_code, response_dict)
        """
        try:
            # Step 1: Verify signature
            event = self._verify_signature(payload, signature)
            
            if not event:
                # Invalid signature
                logger.warning("Stripe webhook signature verification failed")
                return 400, {"error": "Invalid signature"}
            
            # Step 2-5: Process event through billing service
            success = self.billing_service.process_webhook_event(event)
            
            if success:
                return 200, {"status": "success"}
            else:
                # Processing failed but we still return 200 to avoid retries
                logger.error(f"Failed to process webhook event: {event.get('id')}")
                return 200, {"status": "received"}
                
        except Exception as e:
            # NEVER throw - log and return 200
            logger.exception(f"Unexpected error processing webhook: {e}")
            return 200, {"status": "received"}
    
    def _verify_signature(
        self,
        payload: bytes,
        signature: str,
    ) -> Optional[dict]:
        """
        Verify Stripe webhook signature.
        
        Args:
            payload: Raw webhook payload
            signature: Stripe signature header
            
        Returns:
            Verified event dict or None if invalid
        """
        try:
            event = self.stripe_client.verify_webhook_signature(
                payload=payload,
                signature=signature,
            )
            return event
        except ValueError as e:
            # Malformed JSON - log but don't fail
            logger.warning(f"Signature verification failed (malformed payload): {e}")
            return None
        except Exception as e:
            logger.warning(f"Signature verification failed: {e}")
            return None

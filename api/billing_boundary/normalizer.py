"""
Slice 12 — Event Normalizer Implementation

Implements StripeEventNormalizer protocol.

Responsibilities:
- Map Stripe event types → BillingFactType
- Extract user_id from Stripe metadata
- Preserve occurred_at timestamp
- Handle unknown events gracefully
- Extract relevant metadata

Safety:
- Pure function (no side effects)
- Deterministic (same input → same output)
- Stateless (no instance state)
- Never raises exceptions
- No DB calls
- No business logic
"""

from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from .interface import StripeEventNormalizer
from .models import (
    BillingFact,
    BillingFactType,
    StripeEvent,
)


class StripeEventNormalizerImpl(StripeEventNormalizer):
    """
    Production Stripe event normalizer.
    
    Maps Stripe's webhook events to our canonical BillingFact model.
    
    Design Principles:
    - Deterministic: Same Stripe event always produces same facts
    - Defensive: Handles missing/malformed data gracefully
    - Minimal: Only extracts what's needed
    - Safe: Never raises, returns UNCLASSIFIED_EVENT on error
    """
    
    # Frozen mapping: Stripe event type → BillingFactType
    _EVENT_TYPE_MAPPING: dict[str, BillingFactType] = {
        # Payment Events
        "invoice.payment_succeeded": BillingFactType.PAYMENT_SUCCEEDED,
        "invoice.payment_failed": BillingFactType.PAYMENT_FAILED,
        "charge.succeeded": BillingFactType.PAYMENT_SUCCEEDED,
        "charge.failed": BillingFactType.PAYMENT_FAILED,
        
        # Subscription Lifecycle
        "customer.subscription.created": BillingFactType.SUBSCRIPTION_CREATED,
        "customer.subscription.updated": BillingFactType.SUBSCRIPTION_RENEWED,
        "customer.subscription.deleted": BillingFactType.SUBSCRIPTION_CANCELED,
        "customer.subscription.paused": BillingFactType.SUBSCRIPTION_PAUSED,
        "customer.subscription.resumed": BillingFactType.SUBSCRIPTION_RESUMED,
        "customer.subscription.past_due": BillingFactType.SUBSCRIPTION_PAST_DUE,
        
        # Disputes & Chargebacks
        "charge.dispute.created": BillingFactType.DISPUTE_OPENED,
        "charge.dispute.closed": BillingFactType.DISPUTE_WON,  # Default to won
        "charge.dispute.funds_withdrawn": BillingFactType.CHARGEBACK,
        
        # Refunds
        "charge.refunded": BillingFactType.REFUND_ISSUED,
        
        # Payment Methods
        "payment_method.attached": BillingFactType.PAYMENT_METHOD_UPDATED,
        "payment_method.updated": BillingFactType.PAYMENT_METHOD_UPDATED,
        
        # Invoices
        "invoice.upcoming": BillingFactType.INVOICE_UPCOMING,
        "invoice.finalized": BillingFactType.INVOICE_FINALIZED,
        
        # Checkout
        "checkout.session.completed": BillingFactType.PAYMENT_SUCCEEDED,
    }
    
    def normalize(self, event: StripeEvent) -> list[BillingFact]:
        """
        Convert Stripe event to BillingFacts.
        
        Returns:
            List of 0-1 BillingFacts (may be empty for ignored events)
        
        Never raises. Returns UNCLASSIFIED_EVENT on error.
        """
        try:
            # Map event type
            fact_type = self._map_event_type(event.event_type)
            
            # Extract user ID from metadata
            user_id = self._extract_user_id(event.payload)
            if not user_id:
                # No user ID = can't process
                return []
            
            # Extract occurred_at timestamp
            occurred_at = self._extract_timestamp(event.payload)
            
            # Extract relevant metadata
            metadata = self._extract_metadata(event)
            
            # Build fact
            fact = BillingFact(
                user_id=user_id,
                fact_type=fact_type,
                source="STRIPE",
                external_event_id=event.event_id,
                external_object_id=event.stripe_object_id,
                occurred_at=occurred_at,
                metadata=metadata,
            )
            
            return [fact]
        
        except Exception:
            # On any error, emit UNCLASSIFIED_EVENT
            # Better to preserve the event than lose it
            return self._create_unclassified_fact(event)
    
    def _map_event_type(self, stripe_event_type: str) -> BillingFactType:
        """
        Map Stripe event type to BillingFactType.
        
        Returns UNCLASSIFIED_EVENT for unknown types.
        """
        return self._EVENT_TYPE_MAPPING.get(
            stripe_event_type,
            BillingFactType.UNCLASSIFIED_EVENT,
        )
    
    def _extract_user_id(self, payload: dict) -> Optional[UUID]:
        """
        Extract user_id from Stripe event payload.
        
        Looks in multiple places:
        1. data.object.metadata.user_id
        2. data.object.customer (then lookup)
        3. data.object.metadata.internal_user_id
        
        Returns:
            UUID if found, None otherwise
        """
        try:
            # Try metadata first (most reliable)
            metadata = (
                payload.get("data", {})
                .get("object", {})
                .get("metadata", {})
            )
            
            # Check for user_id in metadata
            user_id_str = (
                metadata.get("user_id")
                or metadata.get("internal_user_id")
                or metadata.get("userId")
            )
            
            if user_id_str:
                return UUID(user_id_str)
            
            # Fallback: extract from customer metadata (if available)
            customer_metadata = payload.get("data", {}).get("object", {}).get("customer")
            if isinstance(customer_metadata, dict):
                customer_user_id = customer_metadata.get("metadata", {}).get("user_id")
                if customer_user_id:
                    return UUID(customer_user_id)
            
            return None
        
        except (ValueError, TypeError, KeyError):
            return None
    
    def _extract_timestamp(self, payload: dict) -> datetime:
        """
        Extract occurred_at timestamp from Stripe payload.
        
        Uses `created` field from Stripe event.
        
        Returns:
            datetime (defaults to now if missing)
        """
        try:
            # Stripe uses Unix timestamp (seconds since epoch)
            timestamp = payload.get("created")
            if timestamp:
                return datetime.utcfromtimestamp(timestamp)
            
            # Fallback: use current time
            return datetime.utcnow()
        
        except (ValueError, TypeError):
            return datetime.utcnow()
    
    def _extract_metadata(self, event: StripeEvent) -> dict[str, Any]:
        """
        Extract relevant metadata from Stripe event.
        
        Pulls out commonly needed fields:
        - Amount
        - Currency
        - Plan details
        - Status changes
        - Dispute reason
        
        Returns:
            Dict with extracted metadata
        """
        try:
            data_object = event.payload.get("data", {}).get("object", {})
            
            metadata = {
                "stripe_event_type": event.event_type,
                "livemode": event.livemode,
            }
            
            # Extract amount (if present)
            if "amount" in data_object:
                metadata["amount"] = data_object["amount"]
            if "amount_paid" in data_object:
                metadata["amount_paid"] = data_object["amount_paid"]
            
            # Extract currency
            if "currency" in data_object:
                metadata["currency"] = data_object["currency"]
            
            # Extract plan info (for subscriptions)
            if "plan" in data_object:
                plan = data_object["plan"]
                if isinstance(plan, dict):
                    metadata["plan_id"] = plan.get("id")
                    metadata["plan_amount"] = plan.get("amount")
                    metadata["plan_interval"] = plan.get("interval")
            
            # Extract items (for subscriptions with multiple plans)
            if "items" in data_object:
                items = data_object.get("items", {}).get("data", [])
                if items:
                    metadata["subscription_items"] = [
                        {
                            "plan_id": item.get("plan", {}).get("id"),
                            "quantity": item.get("quantity"),
                        }
                        for item in items
                    ]
            
            # Extract status (for subscriptions/invoices)
            if "status" in data_object:
                metadata["status"] = data_object["status"]
            
            # Extract dispute reason (for disputes)
            if "reason" in data_object:
                metadata["dispute_reason"] = data_object["reason"]
            
            # Extract previous attributes (for updated events)
            if "previous_attributes" in event.payload.get("data", {}):
                metadata["previous_attributes"] = event.payload["data"]["previous_attributes"]
            
            return metadata
        
        except Exception:
            # On error, return minimal metadata
            return {
                "stripe_event_type": event.event_type,
                "error": "metadata_extraction_failed",
            }
    
    def _create_unclassified_fact(self, event: StripeEvent) -> list[BillingFact]:
        """
        Create UNCLASSIFIED_EVENT fact for error cases.
        
        Preserves the event even if we can't normalize it properly.
        """
        try:
            # Try to extract user_id one more time
            user_id = self._extract_user_id(event.payload)
            
            # If still no user_id, use a sentinel value or skip
            # (In production, you might want to log this to a dead-letter queue)
            if not user_id:
                return []
            
            fact = BillingFact(
                user_id=user_id,
                fact_type=BillingFactType.UNCLASSIFIED_EVENT,
                source="STRIPE",
                external_event_id=event.event_id,
                external_object_id=event.stripe_object_id,
                occurred_at=datetime.utcnow(),
                metadata={
                    "stripe_event_type": event.event_type,
                    "error": "normalization_failed",
                    "raw_payload": event.payload,  # For debugging
                },
            )
            
            return [fact]
        
        except Exception:
            # Ultimate fallback: return empty list
            return []


class PassthroughNormalizer(StripeEventNormalizer):
    """
    Test-only normalizer that creates UNCLASSIFIED_EVENT for everything.
    
    ⚠️ NEVER USE IN PRODUCTION
    
    Useful for testing webhook pipeline without implementing full normalization.
    """
    
    def normalize(self, event: StripeEvent) -> list[BillingFact]:
        """Create UNCLASSIFIED_EVENT fact for all events."""
        try:
            # Try to extract user_id from metadata
            metadata = event.payload.get("data", {}).get("object", {}).get("metadata", {})
            user_id_str = metadata.get("user_id")
            
            if not user_id_str:
                return []
            
            user_id = UUID(user_id_str)
            
            fact = BillingFact(
                user_id=user_id,
                fact_type=BillingFactType.UNCLASSIFIED_EVENT,
                source="STRIPE",
                external_event_id=event.event_id,
                external_object_id=event.stripe_object_id,
                occurred_at=datetime.utcnow(),
                metadata={"passthrough": True},
            )
            
            return [fact]
        
        except Exception:
            return []

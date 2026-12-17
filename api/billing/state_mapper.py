"""
Stripe → System State Mapper - Milestone 1.

Maps Stripe events to billing facts and system states.
"""
from typing import Optional, Dict, Any
from uuid import UUID
from datetime import datetime

from api.billing.models import BillingFact, StripeEventType
from api.entitlements.models import SubscriptionState, PlanId


# Stripe plan price ID → Our PlanId mapping
STRIPE_PRICE_TO_PLAN = {
    "price_student": PlanId.STUDENT,
    "price_professional": PlanId.PROFESSIONAL,
    "price_power": PlanId.POWER,
}


class StateMapper:
    """Maps Stripe events to system states and billing facts."""
    
    @staticmethod
    def stripe_event_to_billing_fact(event_data: Dict[str, Any]) -> Optional[BillingFact]:
        """
        Convert Stripe webhook event to normalized BillingFact.
        
        Args:
            event_data: Raw Stripe event data
            
        Returns:
            BillingFact if event is relevant, None otherwise
        """
        event_type_str = event_data.get("type")
        event_id = event_data.get("id")
        
        # Map to our enum
        try:
            event_type = StripeEventType(event_type_str)
        except ValueError:
            # Unknown event type, ignore
            return None
        
        # Extract user_id from metadata
        data_object = event_data.get("data", {}).get("object", {})
        metadata = data_object.get("metadata", {})
        user_id_str = metadata.get("user_id")
        
        if not user_id_str:
            # No user_id, can't process
            return None
        
        user_id = UUID(user_id_str)
        
        # Extract subscription info
        subscription_id = data_object.get("subscription") or data_object.get("id")
        subscription_status = data_object.get("status")
        
        # Extract plan info
        plan_id = None
        if "plan" in data_object:
            price_id = data_object["plan"].get("id")
            plan_id = STRIPE_PRICE_TO_PLAN.get(price_id)
        elif "lines" in data_object:
            # From invoice
            lines = data_object["lines"].get("data", [])
            if lines:
                price_id = lines[0].get("price", {}).get("id")
                plan_id = STRIPE_PRICE_TO_PLAN.get(price_id)
        elif "items" in data_object:
            # From subscription (created/updated/deleted events)
            items = data_object["items"].get("data", [])
            if items:
                price_id = items[0].get("price", {}).get("id")
                plan_id = STRIPE_PRICE_TO_PLAN.get(price_id)
        
        # Determine payment success/failure
        payment_succeeded = False
        is_dispute = False
        
        if event_type == StripeEventType.INVOICE_PAYMENT_SUCCEEDED:
            payment_succeeded = True
        elif event_type == StripeEventType.INVOICE_PAYMENT_FAILED:
            payment_succeeded = False
        elif event_type == StripeEventType.PAYMENT_INTENT_PAYMENT_FAILED:
            payment_succeeded = False
        elif event_type == StripeEventType.CUSTOMER_SUBSCRIPTION_CREATED:
            payment_succeeded = True
        elif event_type == StripeEventType.CHARGE_DISPUTE_CREATED:
            is_dispute = True
        
        timestamp = datetime.fromtimestamp(event_data.get("created", 0))
        
        return BillingFact(
            event_id=event_id,
            event_type=event_type,
            user_id=user_id,
            stripe_subscription_id=subscription_id,
            payment_succeeded=payment_succeeded,
            subscription_status=subscription_status,
            plan_id=plan_id,
            is_dispute=is_dispute,
            timestamp=timestamp,
        )
    
    @staticmethod
    def billing_fact_to_target_state(
        fact: BillingFact,
        current_state: SubscriptionState,
    ) -> Optional[SubscriptionState]:
        """
        Determine target subscription state based on billing fact.
        
        This is where Stripe FACTS → System STATE decisions happen.
        
        Args:
            fact: Billing fact from Stripe
            current_state: Current subscription state
            
        Returns:
            Target state, or None if no transition needed
        """
        # Dispute → LOCKED (immediate)
        if fact.is_dispute:
            return SubscriptionState.LOCKED
        
        # Payment succeeded → ACTIVE
        if fact.payment_succeeded:
            if current_state in [SubscriptionState.GRACE, SubscriptionState.TRIAL]:
                return SubscriptionState.ACTIVE
        
        # Payment failed → GRACE
        if not fact.payment_succeeded and fact.event_type in [
            StripeEventType.INVOICE_PAYMENT_FAILED,
            StripeEventType.PAYMENT_INTENT_PAYMENT_FAILED,
        ]:
            if current_state == SubscriptionState.ACTIVE:
                return SubscriptionState.GRACE
            elif current_state == SubscriptionState.TRIAL:
                return SubscriptionState.GRACE
        
        # Subscription deleted → DOWNGRADED
        if fact.event_type == StripeEventType.CUSTOMER_SUBSCRIPTION_DELETED:
            if current_state != SubscriptionState.DOWNGRADED:
                return SubscriptionState.DOWNGRADED
        
        # Subscription created → ACTIVE
        if fact.event_type == StripeEventType.CUSTOMER_SUBSCRIPTION_CREATED:
            return SubscriptionState.ACTIVE
        
        return None
    
    @staticmethod
    def get_reason_code_for_event(event_type: StripeEventType) -> str:
        """
        Map Stripe event to reason code for Slice 11.
        
        Args:
            event_type: Stripe event type
            
        Returns:
            Reason code string
        """
        from api.jobs.contracts import ReasonCode
        
        mapping = {
            StripeEventType.INVOICE_PAYMENT_SUCCEEDED: ReasonCode.PAYMENT_RECOVERED,
            StripeEventType.INVOICE_PAYMENT_FAILED: ReasonCode.PAYMENT_FAILED,
            StripeEventType.PAYMENT_INTENT_PAYMENT_FAILED: ReasonCode.PAYMENT_FAILED,
            StripeEventType.CUSTOMER_SUBSCRIPTION_CREATED: ReasonCode.BILLING_CYCLE_START,
            StripeEventType.CUSTOMER_SUBSCRIPTION_DELETED: ReasonCode.USER_CANCELED,
            StripeEventType.CHARGE_DISPUTE_CREATED: ReasonCode.CHARGEBACK,
        }
        
        return mapping.get(event_type, ReasonCode.STRIPE_SYNC)

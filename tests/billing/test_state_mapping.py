"""
Test state mapping - Milestone 1.

Tests Stripe event → billing fact → system state mapping.
"""
import pytest
from uuid import uuid4

from api.billing.state_mapper import StateMapper, STRIPE_PRICE_TO_PLAN
from api.billing.models import StripeEventType
from api.entitlements.models import PlanId, SubscriptionState
from api.jobs.contracts import ReasonCode


class TestStateMapping:
    """Test state mapping logic."""
    
    def test_payment_succeeded_from_grace_to_active(self):
        """Test payment succeeded → GRACE to ACTIVE."""
        user_id = uuid4()
        
        # Create Stripe event
        event = {
            "type": "invoice.payment_succeeded",
            "data": {
                "object": {
                    "customer": "cus_test",
                    "subscription": "sub_test",
                    "metadata": {"user_id": str(user_id)},
                    "lines": {
                        "data": [{
                            "price": {
                                "id": "price_professional",
                            }
                        }]
                    },
                }
            }
        }
        
        # Normalize to fact
        fact = StateMapper.stripe_event_to_billing_fact(event)
        
        assert fact is not None
        assert fact.user_id == user_id
        assert fact.event_type == StripeEventType.INVOICE_PAYMENT_SUCCEEDED
        assert fact.payment_succeeded is True
        assert fact.plan_id == PlanId.PROFESSIONAL
        
        # Determine target state from GRACE
        target = StateMapper.billing_fact_to_target_state(fact, SubscriptionState.GRACE)
        assert target == SubscriptionState.ACTIVE
    
    def test_payment_failed_active_to_grace(self):
        """Test payment failed → ACTIVE to GRACE."""
        user_id = uuid4()
        
        # Create Stripe event
        event = {
            "type": "invoice.payment_failed",
            "data": {
                "object": {
                    "customer": "cus_test",
                    "subscription": "sub_test",
                    "metadata": {"user_id": str(user_id)},
                    "lines": {
                        "data": [{
                            "price": {
                                "id": "price_student",
                            }
                        }]
                    },
                }
            }
        }
        
        # Normalize to fact
        fact = StateMapper.stripe_event_to_billing_fact(event)
        
        assert fact.event_type == StripeEventType.INVOICE_PAYMENT_FAILED
        assert fact.payment_succeeded is False
        
        # Determine target state from ACTIVE
        target = StateMapper.billing_fact_to_target_state(fact, SubscriptionState.ACTIVE)
        assert target == SubscriptionState.GRACE
    
    def test_dispute_to_locked(self):
        """Test dispute → LOCKED."""
        user_id = uuid4()
        
        # Create Stripe event
        event = {
            "type": "charge.dispute.created",
            "data": {
                "object": {
                    "charge": "ch_test",
                    "metadata": {"user_id": str(user_id)},
                }
            }
        }
        
        # Normalize to fact
        fact = StateMapper.stripe_event_to_billing_fact(event)
        
        assert fact.event_type == StripeEventType.CHARGE_DISPUTE_CREATED
        
        # Determine target state (any state → LOCKED)
        assert StateMapper.billing_fact_to_target_state(fact, SubscriptionState.ACTIVE) == SubscriptionState.LOCKED
        assert StateMapper.billing_fact_to_target_state(fact, SubscriptionState.GRACE) == SubscriptionState.LOCKED
        assert StateMapper.billing_fact_to_target_state(fact, SubscriptionState.TRIAL) == SubscriptionState.LOCKED
    
    def test_subscription_deleted_to_downgraded(self):
        """Test subscription deleted → DOWNGRADED."""
        user_id = uuid4()
        
        # Create Stripe event
        event = {
            "type": "customer.subscription.deleted",
            "data": {
                "object": {
                    "id": "sub_test",
                    "customer": "cus_test",
                    "metadata": {"user_id": str(user_id)},
                    "items": {
                        "data": [{
                            "price": {
                                "id": "price_power",
                            }
                        }]
                    },
                }
            }
        }
        
        # Normalize to fact
        fact = StateMapper.stripe_event_to_billing_fact(event)
        
        assert fact.event_type == StripeEventType.CUSTOMER_SUBSCRIPTION_DELETED
        
        # Determine target state
        target = StateMapper.billing_fact_to_target_state(fact, SubscriptionState.ACTIVE)
        assert target == SubscriptionState.DOWNGRADED
    
    def test_subscription_created_to_active(self):
        """Test subscription created → ACTIVE."""
        user_id = uuid4()
        
        # Create Stripe event
        event = {
            "type": "customer.subscription.created",
            "data": {
                "object": {
                    "id": "sub_test",
                    "customer": "cus_test",
                    "metadata": {"user_id": str(user_id)},
                    "items": {
                        "data": [{
                            "price": {
                                "id": "price_student",
                            }
                        }]
                    },
                }
            }
        }
        
        # Normalize to fact
        fact = StateMapper.stripe_event_to_billing_fact(event)
        
        assert fact.event_type == StripeEventType.CUSTOMER_SUBSCRIPTION_CREATED
        
        # Determine target state
        target = StateMapper.billing_fact_to_target_state(fact, SubscriptionState.TRIAL)
        assert target == SubscriptionState.ACTIVE
    
    def test_reason_code_mapping(self):
        """Test reason code mapping."""
        assert StateMapper.get_reason_code_for_event(
            StripeEventType.INVOICE_PAYMENT_SUCCEEDED
        ) == ReasonCode.PAYMENT_RECOVERED
        
        assert StateMapper.get_reason_code_for_event(
            StripeEventType.INVOICE_PAYMENT_FAILED
        ) == ReasonCode.PAYMENT_FAILED
        
        assert StateMapper.get_reason_code_for_event(
            StripeEventType.CHARGE_DISPUTE_CREATED
        ) == ReasonCode.CHARGEBACK
        
        assert StateMapper.get_reason_code_for_event(
            StripeEventType.CUSTOMER_SUBSCRIPTION_DELETED
        ) == ReasonCode.USER_CANCELED
    
    def test_stripe_price_to_plan_mapping(self):
        """Test Stripe price ID to plan mapping."""
        assert STRIPE_PRICE_TO_PLAN["price_student"] == PlanId.STUDENT
        assert STRIPE_PRICE_TO_PLAN["price_professional"] == PlanId.PROFESSIONAL
        assert STRIPE_PRICE_TO_PLAN["price_power"] == PlanId.POWER

"""
Test event normalization - Milestone 1.

Tests normalization of Stripe events to BillingFact.
"""
import pytest
from uuid import uuid4

from api.billing.state_mapper import StateMapper
from api.billing.models import StripeEventType, BillingFact
from api.entitlements.models import PlanId


class TestEventNormalization:
    """Test event normalization."""
    
    def test_normalize_payment_succeeded(self):
        """Test normalizing payment succeeded event."""
        user_id = uuid4()
        
        event = {
            "id": "evt_test",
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
        
        fact = StateMapper.stripe_event_to_billing_fact(event)
        
        assert fact is not None
        assert fact.user_id == user_id
        assert fact.event_type == StripeEventType.INVOICE_PAYMENT_SUCCEEDED
        assert fact.payment_succeeded is True
        assert fact.plan_id == PlanId.PROFESSIONAL
    
    def test_normalize_payment_failed(self):
        """Test normalizing payment failed event."""
        user_id = uuid4()
        
        event = {
            "id": "evt_test",
            "type": "invoice.payment_failed",
            "data": {
                "object": {
                    "customer": "cus_test",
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
        
        fact = StateMapper.stripe_event_to_billing_fact(event)
        
        assert fact is not None
        assert fact.user_id == user_id
        assert fact.event_type == StripeEventType.INVOICE_PAYMENT_FAILED
        assert fact.payment_succeeded is False
        assert fact.plan_id == PlanId.STUDENT
    
    def test_normalize_subscription_created(self):
        """Test normalizing subscription created event."""
        user_id = uuid4()
        
        event = {
            "id": "evt_test",
            "type": "customer.subscription.created",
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
        
        fact = StateMapper.stripe_event_to_billing_fact(event)
        
        assert fact is not None
        assert fact.event_type == StripeEventType.CUSTOMER_SUBSCRIPTION_CREATED
        assert fact.plan_id == PlanId.POWER
    
    def test_normalize_dispute(self):
        """Test normalizing dispute event."""
        user_id = uuid4()
        
        event = {
            "id": "evt_test",
            "type": "charge.dispute.created",
            "data": {
                "object": {
                    "charge": "ch_test",
                    "metadata": {"user_id": str(user_id)},
                }
            }
        }
        
        fact = StateMapper.stripe_event_to_billing_fact(event)
        
        assert fact is not None
        assert fact.event_type == StripeEventType.CHARGE_DISPUTE_CREATED
        assert fact.user_id == user_id
    
    def test_normalize_irrelevant_event(self):
        """Test normalizing irrelevant event type."""
        event = {
            "id": "evt_test",
            "type": "customer.updated",
            "data": {
                "object": {
                    "id": "cus_test",
                }
            }
        }
        
        fact = StateMapper.stripe_event_to_billing_fact(event)
        
        # Should return None for irrelevant events
        assert fact is None
    
    def test_normalize_missing_user_id(self):
        """Test normalizing event with missing user_id."""
        event = {
            "id": "evt_test",
            "type": "invoice.payment_succeeded",
            "data": {
                "object": {
                    "customer": "cus_test",
                    "metadata": {},  # No user_id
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
        
        fact = StateMapper.stripe_event_to_billing_fact(event)
        
        # Should return None if user_id missing
        assert fact is None
    
    def test_normalize_unknown_price(self):
        """Test normalizing event with unknown price ID."""
        user_id = uuid4()
        
        event = {
            "id": "evt_test",
            "type": "invoice.payment_succeeded",
            "data": {
                "object": {
                    "customer": "cus_test",
                    "metadata": {"user_id": str(user_id)},
                    "lines": {
                        "data": [{
                            "price": {
                                "id": "price_unknown",
                            }
                        }]
                    },
                }
            }
        }
        
        fact = StateMapper.stripe_event_to_billing_fact(event)
        
        # Should still create fact but plan_id will be None
        assert fact is not None
        assert fact.plan_id is None

import pytest
pytestmark = pytest.mark.skip(reason="Stripe billing_boundary deleted in Phase 0.3 � tests reference dead code")

"""
Unit Tests — Event Normalizer

Tests for StripeEventNormalizer implementation.

Design Constraints Tested:
- ✅ Deterministic (same input → same output)
- ✅ Stateless (no instance state)
- ✅ Never raises exceptions
- ✅ No DB calls
- ✅ No business logic
- ✅ Handles all event types
"""

import pytest
from datetime import datetime
from uuid import UUID, uuid4

from api.billing_boundary.normalizer import (
    StripeEventNormalizerImpl,
    PassthroughNormalizer,
)
from api.billing_boundary.models import (
    BillingFact,
    BillingFactType,
    StripeEvent,
)


class TestStripeEventNormalizerImpl:
    """Test suite for event normalizer."""
    
    @pytest.fixture
    def normalizer(self):
        """Create normalizer instance."""
        return StripeEventNormalizerImpl()
    
    @pytest.fixture
    def user_id(self):
        """Sample user ID."""
        return uuid4()
    
    def test_payment_succeeded_normalization(self, normalizer, user_id):
        """Test normalization of invoice.payment_succeeded event."""
        stripe_event = StripeEvent(
            event_id="evt_payment_success",
            event_type="invoice.payment_succeeded",
            stripe_object_id="in_123",
            payload={
                "id": "evt_payment_success",
                "type": "invoice.payment_succeeded",
                "created": 1234567890,
                "data": {
                    "object": {
                        "id": "in_123",
                        "amount_paid": 2000,
                        "currency": "usd",
                        "metadata": {"user_id": str(user_id)},
                    }
                },
            },
            received_at=datetime.utcnow(),
            livemode=True,
        )
        
        facts = normalizer.normalize(stripe_event)
        
        assert len(facts) == 1
        fact = facts[0]
        assert fact.user_id == user_id
        assert fact.fact_type == BillingFactType.PAYMENT_SUCCEEDED
        assert fact.source == "STRIPE"
        assert fact.external_event_id == "evt_payment_success"
        assert fact.external_object_id == "in_123"
        assert fact.metadata["amount_paid"] == 2000
        assert fact.metadata["currency"] == "usd"
    
    def test_payment_failed_normalization(self, normalizer, user_id):
        """Test normalization of invoice.payment_failed event."""
        stripe_event = StripeEvent(
            event_id="evt_payment_failed",
            event_type="invoice.payment_failed",
            stripe_object_id="in_456",
            payload={
                "id": "evt_payment_failed",
                "type": "invoice.payment_failed",
                "created": 1234567890,
                "data": {
                    "object": {
                        "id": "in_456",
                        "metadata": {"user_id": str(user_id)},
                    }
                },
            },
            received_at=datetime.utcnow(),
            livemode=True,
        )
        
        facts = normalizer.normalize(stripe_event)
        
        assert len(facts) == 1
        assert facts[0].fact_type == BillingFactType.PAYMENT_FAILED
    
    def test_subscription_created_normalization(self, normalizer, user_id):
        """Test normalization of customer.subscription.created event."""
        stripe_event = StripeEvent(
            event_id="evt_sub_created",
            event_type="customer.subscription.created",
            stripe_object_id="sub_123",
            payload={
                "created": 1234567890,
                "data": {
                    "object": {
                        "id": "sub_123",
                        "metadata": {"user_id": str(user_id)},
                        "plan": {
                            "id": "plan_premium",
                            "amount": 2000,
                            "interval": "month",
                        },
                    }
                },
            },
            received_at=datetime.utcnow(),
            livemode=True,
        )
        
        facts = normalizer.normalize(stripe_event)
        
        assert len(facts) == 1
        assert facts[0].fact_type == BillingFactType.SUBSCRIPTION_CREATED
        assert facts[0].metadata["plan_id"] == "plan_premium"
        assert facts[0].metadata["plan_amount"] == 2000
    
    def test_subscription_canceled_normalization(self, normalizer, user_id):
        """Test normalization of customer.subscription.deleted event."""
        stripe_event = StripeEvent(
            event_id="evt_sub_canceled",
            event_type="customer.subscription.deleted",
            stripe_object_id="sub_456",
            payload={
                "created": 1234567890,
                "data": {
                    "object": {
                        "id": "sub_456",
                        "metadata": {"user_id": str(user_id)},
                        "status": "canceled",
                    }
                },
            },
            received_at=datetime.utcnow(),
            livemode=True,
        )
        
        facts = normalizer.normalize(stripe_event)
        
        assert len(facts) == 1
        assert facts[0].fact_type == BillingFactType.SUBSCRIPTION_CANCELED
        assert facts[0].metadata["status"] == "canceled"
    
    def test_dispute_opened_normalization(self, normalizer, user_id):
        """Test normalization of charge.dispute.created event."""
        stripe_event = StripeEvent(
            event_id="evt_dispute",
            event_type="charge.dispute.created",
            stripe_object_id="dp_123",
            payload={
                "created": 1234567890,
                "data": {
                    "object": {
                        "id": "dp_123",
                        "metadata": {"user_id": str(user_id)},
                        "reason": "fraudulent",
                    }
                },
            },
            received_at=datetime.utcnow(),
            livemode=True,
        )
        
        facts = normalizer.normalize(stripe_event)
        
        assert len(facts) == 1
        assert facts[0].fact_type == BillingFactType.DISPUTE_OPENED
        assert facts[0].metadata["dispute_reason"] == "fraudulent"
    
    def test_refund_issued_normalization(self, normalizer, user_id):
        """Test normalization of charge.refunded event."""
        stripe_event = StripeEvent(
            event_id="evt_refund",
            event_type="charge.refunded",
            stripe_object_id="ch_123",
            payload={
                "created": 1234567890,
                "data": {
                    "object": {
                        "id": "ch_123",
                        "metadata": {"user_id": str(user_id)},
                        "amount": 2000,
                        "currency": "usd",
                    }
                },
            },
            received_at=datetime.utcnow(),
            livemode=True,
        )
        
        facts = normalizer.normalize(stripe_event)
        
        assert len(facts) == 1
        assert facts[0].fact_type == BillingFactType.REFUND_ISSUED
    
    def test_unknown_event_type(self, normalizer, user_id):
        """Test that unknown event types produce UNCLASSIFIED_EVENT."""
        stripe_event = StripeEvent(
            event_id="evt_unknown",
            event_type="some.unknown.event",
            stripe_object_id="obj_123",
            payload={
                "created": 1234567890,
                "data": {
                    "object": {
                        "id": "obj_123",
                        "metadata": {"user_id": str(user_id)},
                    }
                },
            },
            received_at=datetime.utcnow(),
            livemode=True,
        )
        
        facts = normalizer.normalize(stripe_event)
        
        assert len(facts) == 1
        assert facts[0].fact_type == BillingFactType.UNCLASSIFIED_EVENT
    
    def test_missing_user_id_returns_empty(self, normalizer):
        """Test that events without user_id return empty list."""
        stripe_event = StripeEvent(
            event_id="evt_no_user",
            event_type="invoice.payment_succeeded",
            stripe_object_id="in_123",
            payload={
                "created": 1234567890,
                "data": {
                    "object": {
                        "id": "in_123",
                        # No metadata with user_id
                    }
                },
            },
            received_at=datetime.utcnow(),
            livemode=True,
        )
        
        facts = normalizer.normalize(stripe_event)
        
        # Should return empty list (can't process without user_id)
        assert len(facts) == 0
    
    def test_malformed_payload_creates_unclassified(self, normalizer, user_id):
        """Test that malformed payloads are handled gracefully."""
        stripe_event = StripeEvent(
            event_id="evt_malformed",
            event_type="invoice.payment_succeeded",
            stripe_object_id="in_123",
            payload={
                "created": 1234567890,
                "data": {
                    "object": {
                        "metadata": {"user_id": str(user_id)},
                        # Missing other fields - will trigger error handling
                    }
                },
            },
            received_at=datetime.utcnow(),
            livemode=True,
        )
        
        # Should not raise - should return facts
        facts = normalizer.normalize(stripe_event)
        
        # Should get at least UNCLASSIFIED_EVENT or empty
        assert isinstance(facts, list)
    
    def test_deterministic_normalization(self, normalizer, user_id):
        """Test that same input always produces same output."""
        stripe_event = StripeEvent(
            event_id="evt_deterministic",
            event_type="invoice.payment_succeeded",
            stripe_object_id="in_123",
            payload={
                "created": 1234567890,
                "data": {
                    "object": {
                        "id": "in_123",
                        "metadata": {"user_id": str(user_id)},
                        "amount": 2000,
                    }
                },
            },
            received_at=datetime.utcnow(),
            livemode=True,
        )
        
        # Normalize multiple times
        results = [normalizer.normalize(stripe_event) for _ in range(5)]
        
        # All results should have same structure
        assert all(len(r) == 1 for r in results)
        assert all(r[0].fact_type == BillingFactType.PAYMENT_SUCCEEDED for r in results)
        assert all(r[0].user_id == user_id for r in results)
    
    def test_never_raises_exception(self, normalizer):
        """Test that normalizer never raises exceptions."""
        # Try various malformed inputs
        test_cases = [
            StripeEvent(
                event_id="evt_1",
                event_type="invalid",
                stripe_object_id="obj",
                payload={},
                received_at=datetime.utcnow(),
                livemode=True,
            ),
            StripeEvent(
                event_id="evt_2",
                event_type="invoice.payment_succeeded",
                stripe_object_id="obj",
                payload={"data": None},  # Malformed
                received_at=datetime.utcnow(),
                livemode=True,
            ),
        ]
        
        for event in test_cases:
            try:
                facts = normalizer.normalize(event)
                assert isinstance(facts, list)
            except Exception as e:
                pytest.fail(f"Normalizer raised exception: {e}")
    
    def test_metadata_extraction(self, normalizer, user_id):
        """Test that metadata is correctly extracted."""
        stripe_event = StripeEvent(
            event_id="evt_metadata",
            event_type="customer.subscription.updated",
            stripe_object_id="sub_123",
            payload={
                "created": 1234567890,
                "data": {
                    "object": {
                        "id": "sub_123",
                        "metadata": {"user_id": str(user_id)},
                        "status": "active",
                        "plan": {
                            "id": "plan_premium",
                            "amount": 2000,
                            "interval": "month",
                        },
                        "items": {
                            "data": [
                                {
                                    "plan": {"id": "plan_1"},
                                    "quantity": 5,
                                }
                            ]
                        },
                    },
                    "previous_attributes": {
                        "status": "trialing",
                    },
                },
            },
            received_at=datetime.utcnow(),
            livemode=True,
        )
        
        facts = normalizer.normalize(stripe_event)
        
        assert len(facts) == 1
        metadata = facts[0].metadata
        
        # Verify all metadata extracted
        assert metadata["status"] == "active"
        assert metadata["plan_id"] == "plan_premium"
        assert metadata["plan_amount"] == 2000
        assert metadata["plan_interval"] == "month"
        assert "subscription_items" in metadata
        assert "previous_attributes" in metadata
    
    def test_timestamp_extraction(self, normalizer, user_id):
        """Test that occurred_at timestamp is correctly extracted."""
        timestamp = 1234567890
        
        stripe_event = StripeEvent(
            event_id="evt_timestamp",
            event_type="invoice.payment_succeeded",
            stripe_object_id="in_123",
            payload={
                "created": timestamp,
                "data": {
                    "object": {
                        "id": "in_123",
                        "metadata": {"user_id": str(user_id)},
                    }
                },
            },
            received_at=datetime.utcnow(),
            livemode=True,
        )
        
        facts = normalizer.normalize(stripe_event)
        
        assert len(facts) == 1
        # Should extract timestamp from payload
        expected_dt = datetime.utcfromtimestamp(timestamp)
        assert facts[0].occurred_at == expected_dt
    
    def test_all_event_type_mappings(self, normalizer, user_id):
        """Test that all documented event types are mapped."""
        event_type_mappings = {
            "invoice.payment_succeeded": BillingFactType.PAYMENT_SUCCEEDED,
            "invoice.payment_failed": BillingFactType.PAYMENT_FAILED,
            "customer.subscription.created": BillingFactType.SUBSCRIPTION_CREATED,
            "customer.subscription.updated": BillingFactType.SUBSCRIPTION_RENEWED,
            "customer.subscription.deleted": BillingFactType.SUBSCRIPTION_CANCELED,
            "charge.dispute.created": BillingFactType.DISPUTE_OPENED,
            "charge.refunded": BillingFactType.REFUND_ISSUED,
        }
        
        for stripe_type, expected_fact_type in event_type_mappings.items():
            stripe_event = StripeEvent(
                event_id=f"evt_{stripe_type}",
                event_type=stripe_type,
                stripe_object_id="obj_123",
                payload={
                    "created": 1234567890,
                    "data": {
                        "object": {
                            "id": "obj_123",
                            "metadata": {"user_id": str(user_id)},
                        }
                    },
                },
                received_at=datetime.utcnow(),
                livemode=True,
            )
            
            facts = normalizer.normalize(stripe_event)
            
            assert len(facts) == 1
            assert facts[0].fact_type == expected_fact_type


class TestPassthroughNormalizer:
    """Test suite for passthrough normalizer (testing utility)."""
    
    def test_always_unclassified(self):
        """Test that passthrough normalizer always creates UNCLASSIFIED_EVENT."""
        normalizer = PassthroughNormalizer()
        user_id = uuid4()
        
        stripe_event = StripeEvent(
            event_id="evt_test",
            event_type="invoice.payment_succeeded",
            stripe_object_id="in_123",
            payload={
                "created": 1234567890,
                "data": {
                    "object": {
                        "metadata": {"user_id": str(user_id)},
                    }
                },
            },
            received_at=datetime.utcnow(),
            livemode=True,
        )
        
        facts = normalizer.normalize(stripe_event)
        
        assert len(facts) == 1
        assert facts[0].fact_type == BillingFactType.UNCLASSIFIED_EVENT


# Design Constraint Validation Tests
class TestDesignConstraints:
    """Validate design constraints are met."""
    
    def test_stateless_operation(self):
        """Test that normalizer has no instance state."""
        normalizer = StripeEventNormalizerImpl()
        
        # Check that normalizer has no mutable state
        # (only the frozen mapping should exist)
        state_vars = [
            attr for attr in dir(normalizer)
            if not attr.startswith('_') and not callable(getattr(normalizer, attr))
        ]
        
        # Should have no public state variables
        assert len(state_vars) == 0
    
    def test_no_side_effects(self):
        """Test that normalization has no side effects."""
        normalizer = StripeEventNormalizerImpl()
        user_id = uuid4()
        
        stripe_event = StripeEvent(
            event_id="evt_side_effect",
            event_type="invoice.payment_succeeded",
            stripe_object_id="in_123",
            payload={
                "created": 1234567890,
                "data": {
                    "object": {
                        "id": "in_123",
                        "metadata": {"user_id": str(user_id)},
                    }
                },
            },
            received_at=datetime.utcnow(),
            livemode=True,
        )
        
        # Normalize should not modify input
        original_payload = stripe_event.payload.copy()
        normalizer.normalize(stripe_event)
        
        # Input should be unchanged (frozen model enforces this)
        assert stripe_event.payload == original_payload
    
    def test_immutable_output(self):
        """Test that BillingFacts are immutable."""
        normalizer = StripeEventNormalizerImpl()
        user_id = uuid4()
        
        stripe_event = StripeEvent(
            event_id="evt_immutable",
            event_type="invoice.payment_succeeded",
            stripe_object_id="in_123",
            payload={
                "created": 1234567890,
                "data": {
                    "object": {
                        "metadata": {"user_id": str(user_id)},
                    }
                },
            },
            received_at=datetime.utcnow(),
            livemode=True,
        )
        
        facts = normalizer.normalize(stripe_event)
        
        # BillingFact should be frozen (Pydantic frozen=True)
        with pytest.raises(Exception):
            facts[0].user_id = uuid4()

"""
Test grace period and lock logic - Milestone 1.

Tests grace abuse detection and locking.
"""
import pytest
from uuid import uuid4

from api.billing.service import BillingService
from api.billing.models import StripeEventType
from api.entitlements.models import SubscriptionState
from api.persistence.billing_repo import BillingRepository


class TestGraceLock:
    """Test grace period and lock logic."""
    
    @pytest.fixture
    def repositories(self):
        """Create repositories."""
        billing_repo = BillingRepository()
        return billing_repo
    
    @pytest.fixture
    def orchestrator(self):
        """Mock orchestrator."""
        class MockOrchestrator:
            def __init__(self):
                self.calls = []
            
            def enforce_billing_state(self, user_id, target_state, reason):
                self.calls.append({
                    "user_id": user_id,
                    "target_state": target_state,
                    "reason": reason,
                })
        
        return MockOrchestrator()
    
    @pytest.fixture
    def billing_service(self, repositories, orchestrator):
        """Create billing service (Phase 12.0 — Stripe removed)."""
        billing_repo = repositories
        return BillingService(
            billing_repo=billing_repo,
            orchestrator=orchestrator,
        )
    
    @pytest.mark.skip(reason="Track 12 Phase 12.0: process_webhook_event removed (Stripe)")
    def test_grace_cycle_increment(self, billing_service, repositories):
        """Test grace cycle increments."""
        billing_repo = repositories
        user_id = uuid4()
        
        # Create initial state
        billing_repo.create_initial_state(user_id)
        
        # Simulate payment failure → GRACE
        event1 = {
            "id": "evt_1",
            "type": "invoice.payment_failed",
            "data": {
                "object": {
                    "customer": "cus_test",
                    "metadata": {"user_id": str(user_id)},
                    "lines": {
                        "data": [{
                            "price": {"id": "price_professional"}
                        }]
                    },
                }
            }
        }
        
        billing_service.process_webhook_event(event1)
        
        # Check grace cycles
        state = billing_repo.get_billing_state(user_id)
        assert state.grace_cycles == 1
        
        # Simulate payment success → ACTIVE
        event2 = {
            "id": "evt_2",
            "type": "invoice.payment_succeeded",
            "data": {
                "object": {
                    "customer": "cus_test",
                    "metadata": {"user_id": str(user_id)},
                    "lines": {
                        "data": [{
                            "price": {"id": "price_professional"}
                        }]
                    },
                }
            }
        }
        
        billing_service.process_webhook_event(event2)
        
        # Grace cycles should NOT reset
        state = billing_repo.get_billing_state(user_id)
        assert state.grace_cycles == 1
    
    @pytest.mark.skip(reason="Track 12 Phase 12.0: process_webhook_event removed (Stripe)")
    def test_grace_abuse_detection(self, billing_service, repositories, orchestrator):
        """Test GRACE → ACTIVE → GRACE → ACTIVE → GRACE = LOCKED."""
        billing_repo = repositories
        user_id = uuid4()
        
        # Create initial state in ACTIVE
        billing_repo.create_initial_state(user_id)
        billing_repo.update_subscription_state(user_id, subscription_state=SubscriptionState.ACTIVE)
        
        # Cycle 1: ACTIVE → GRACE
        event1 = {
            "id": "evt_1",
            "type": "invoice.payment_failed",
            "data": {
                "object": {
                    "customer": "cus_test",
                    "metadata": {"user_id": str(user_id)},
                    "lines": {
                        "data": [{
                            "price": {"id": "price_professional"}
                        }]
                    },
                }
            }
        }
        billing_service.process_webhook_event(event1)
        assert billing_repo.get_billing_state(user_id).grace_cycles == 1
        
        # Cycle 1: GRACE → ACTIVE
        event2 = {
            "id": "evt_2",
            "type": "invoice.payment_succeeded",
            "data": {
                "object": {
                    "customer": "cus_test",
                    "metadata": {"user_id": str(user_id)},
                    "lines": {
                        "data": [{
                            "price": {"id": "price_professional"}
                        }]
                    },
                }
            }
        }
        billing_service.process_webhook_event(event2)
        
        # Cycle 2: ACTIVE → GRACE
        event3 = {
            "id": "evt_3",
            "type": "invoice.payment_failed",
            "data": {
                "object": {
                    "customer": "cus_test",
                    "metadata": {"user_id": str(user_id)},
                    "lines": {
                        "data": [{
                            "price": {"id": "price_professional"}
                        }]
                    },
                }
            }
        }
        billing_service.process_webhook_event(event3)
        assert billing_repo.get_billing_state(user_id).grace_cycles == 2
        
        # Cycle 2: GRACE → ACTIVE
        event4 = {
            "id": "evt_4",
            "type": "invoice.payment_succeeded",
            "data": {
                "object": {
                    "customer": "cus_test",
                    "metadata": {"user_id": str(user_id)},
                    "lines": {
                        "data": [{
                            "price": {"id": "price_professional"}
                        }]
                    },
                }
            }
        }
        billing_service.process_webhook_event(event4)
        
        # Cycle 3: ACTIVE → GRACE (triggers lock)
        event5 = {
            "id": "evt_5",
            "type": "invoice.payment_failed",
            "data": {
                "object": {
                    "customer": "cus_test",
                    "metadata": {"user_id": str(user_id)},
                    "lines": {
                        "data": [{
                            "price": {"id": "price_professional"}
                        }]
                    },
                }
            }
        }
        billing_service.process_webhook_event(event5)
        
        # Should be locked after 3 grace cycles
        assert billing_repo.get_billing_state(user_id).grace_cycles == 3
        
        # Verify orchestrator was called with LOCKED state
        lock_calls = [c for c in orchestrator.calls if c["target_state"] == SubscriptionState.LOCKED]
        assert len(lock_calls) > 0

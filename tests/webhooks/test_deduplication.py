"""
Test event deduplication - Milestone 1.

NOTE: Skipped — Track 12 Phase 12.0: Stripe removed. Payments via RevenueCat.
"""
import pytest

pytestmark = pytest.mark.skip(reason="Track 12 Phase 12.0: Stripe removed")
pytest.skip("Track 12 Phase 12.0: Stripe removed", allow_module_level=True)

from uuid import uuid4

from api.persistence.stripe_repo import StripeRepository
from api.billing.service import BillingService
from api.billing.stripe_client import StripeClient
from api.persistence.billing_repo import BillingRepository


class TestDeduplication:
    """Test event deduplication."""
    
    @pytest.fixture
    def repositories(self):
        """Create repositories."""
        stripe_repo = StripeRepository()
        billing_repo = BillingRepository()
        return stripe_repo, billing_repo
    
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
        """Create billing service."""
        stripe_repo, billing_repo = repositories
        
        class MockStripeClient:
            pass
        
        return BillingService(
            stripe_client=MockStripeClient(),
            stripe_repo=stripe_repo,
            billing_repo=billing_repo,
            orchestrator=orchestrator,
        )
    
    def test_duplicate_event_not_processed(self, billing_service, repositories, orchestrator):
        """Test duplicate event is not processed twice."""
        stripe_repo, billing_repo = repositories
        user_id = uuid4()
        
        # Create initial state
        billing_repo.create_initial_state(user_id)
        
        event = {
            "id": "evt_duplicate",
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
        
        # Process first time
        result1 = billing_service.process_webhook_event(event)
        assert result1 is True
        
        # Verify processed
        assert stripe_repo.is_duplicate_event("evt_duplicate")
        
        # Get orchestrator calls count
        calls_count_1 = len(orchestrator.calls)
        
        # Process second time (duplicate)
        result2 = billing_service.process_webhook_event(event)
        assert result2 is True
        
        # Verify no new orchestrator calls
        calls_count_2 = len(orchestrator.calls)
        assert calls_count_2 == calls_count_1
    
    def test_different_events_both_processed(self, billing_service, repositories, orchestrator):
        """Test different events are both processed."""
        stripe_repo, billing_repo = repositories
        user_id = uuid4()
        
        # Create initial state
        billing_repo.create_initial_state(user_id)
        
        event1 = {
            "id": "evt_1",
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
        
        event2 = {
            "id": "evt_2",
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
        
        # Process both
        billing_service.process_webhook_event(event1)
        billing_service.process_webhook_event(event2)
        
        # Verify both marked as processed
        assert stripe_repo.is_duplicate_event("evt_1")
        assert stripe_repo.is_duplicate_event("evt_2")
        
        # Verify both processed (orchestrator called twice)
        assert len(orchestrator.calls) >= 2

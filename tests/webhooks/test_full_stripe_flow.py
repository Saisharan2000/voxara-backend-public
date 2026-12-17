"""
Test full Stripe integration flow - Milestone 1.

NOTE: Skipped — Track 12 Phase 12.0: Stripe removed. Payments via RevenueCat.
"""
import pytest
import pytest

pytestmark = pytest.mark.skip(reason="Track 12 Phase 12.0: Stripe removed")
pytest.skip("Track 12 Phase 12.0: Stripe removed", allow_module_level=True)

from uuid import uuid4
from datetime import datetime

from api.billing.service import BillingService
from api.billing.stripe_client import StripeClient
from api.billing.checkout import CheckoutService
from api.billing.credits import PLAN_CREDITS
from api.entitlements.models import PlanId, SubscriptionState
from api.persistence.stripe_repo import StripeRepository
from api.persistence.billing_repo import BillingRepository


class TestFullStripeFlow:
    """Test complete Stripe integration flows."""
    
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
    def stripe_client(self):
        """Mock Stripe client."""
        class MockStripeClient:
            def __init__(self):
                self.customers = {}
                self.sessions = {}
            
            def create_customer(self, email, metadata):
                customer_id = f"cus_{uuid4().hex[:14]}"
                self.customers[customer_id] = {
                    "email": email,
                    "metadata": metadata,
                }
                return customer_id
            
            def create_checkout_session(
                self,
                customer_id,
                price_id,
                success_url,
                cancel_url,
                metadata,
            ):
                from api.billing.models import CheckoutSession
                session_id = f"cs_{uuid4().hex[:24]}"
                return CheckoutSession(
                    session_id=session_id,
                    checkout_url=f"https://checkout.stripe.com/{session_id}",
                    customer_id=customer_id,
                )
        
        return MockStripeClient()
    
    @pytest.fixture
    def billing_service(self, stripe_client, repositories, orchestrator):
        """Create billing service."""
        stripe_repo, billing_repo = repositories
        
        return BillingService(
            stripe_client=stripe_client,
            stripe_repo=stripe_repo,
            billing_repo=billing_repo,
            orchestrator=orchestrator,
        )
    
    def test_complete_checkout_to_active_flow(self, billing_service, repositories, orchestrator):
        """Test: Checkout → Payment → ACTIVE → Credits."""
        stripe_repo, billing_repo = repositories
        user_id = uuid4()
        email = "test@example.com"
        
        # Create initial state
        billing_repo.create_initial_state(user_id)
        
        # Step 1: Create checkout session
        session = billing_service.create_checkout_session(
            user_id=user_id,
            email=email,
            plan_id=PlanId.PROFESSIONAL,
            success_url="https://app.com/success",
            cancel_url="https://app.com/cancel",
        )
        
        assert session.session_id.startswith("cs_")
        
        # Step 2: Simulate Stripe webhook for payment success
        payment_event = {
            "id": "evt_payment",
            "type": "invoice.payment_succeeded",
            "data": {
                "object": {
                    "customer": session.customer_id,
                    "metadata": {"user_id": str(user_id)},
                    "lines": {
                        "data": [{
                            "price": {"id": "price_professional"}
                        }]
                    },
                }
            }
        }
        
        billing_service.process_webhook_event(payment_event)
        
        # Step 3: Verify state changed to ACTIVE
        state = billing_repo.get_billing_state(user_id)
        assert state.subscription_state == SubscriptionState.ACTIVE
        
        # Step 4: Verify credits refilled
        assert state.credits_remaining == PLAN_CREDITS[PlanId.PROFESSIONAL]
        
        # Step 5: Verify orchestrator called
        active_calls = [c for c in orchestrator.calls if c["target_state"] == SubscriptionState.ACTIVE]
        assert len(active_calls) > 0
    
    def test_payment_failure_to_grace_flow(self, billing_service, repositories, orchestrator):
        """Test: ACTIVE → Payment Failure → GRACE."""
        stripe_repo, billing_repo = repositories
        user_id = uuid4()
        
        # Create state in ACTIVE
        billing_repo.create_initial_state(user_id)
        billing_repo.update_subscription_state(user_id, subscription_state=SubscriptionState.ACTIVE)
        billing_repo.update_credits(user_id, 5000, None)
        
        # Simulate payment failure
        failure_event = {
            "id": "evt_failure",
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
        
        billing_service.process_webhook_event(failure_event)
        
        # Verify state changed to GRACE
        state = billing_repo.get_billing_state(user_id)
        assert state.subscription_state == SubscriptionState.GRACE
        assert state.grace_cycles == 1
        
        # Verify orchestrator called
        grace_calls = [c for c in orchestrator.calls if c["target_state"] == SubscriptionState.GRACE]
        assert len(grace_calls) > 0
    
    def test_cancel_subscription_to_downgraded(self, billing_service, repositories, orchestrator):
        """Test: ACTIVE → Cancel → DOWNGRADED."""
        stripe_repo, billing_repo = repositories
        user_id = uuid4()
        
        # Create state in ACTIVE
        billing_repo.create_initial_state(user_id)
        billing_repo.update_subscription_state(user_id, SubscriptionState.ACTIVE)
        
        # Simulate subscription cancellation
        cancel_event = {
            "id": "evt_cancel",
            "type": "customer.subscription.deleted",
            "data": {
                "object": {
                    "id": "sub_test",
                    "customer": "cus_test",
                    "metadata": {"user_id": str(user_id)},
                    "items": {
                        "data": [{
                            "price": {"id": "price_professional"}
                        }]
                    },
                }
            }
        }
        
        billing_service.process_webhook_event(cancel_event)
        
        # Verify state changed to DOWNGRADED
        state = billing_repo.get_billing_state(user_id)
        assert state.subscription_state == SubscriptionState.DOWNGRADED
        
        # Verify orchestrator called
        downgrade_calls = [c for c in orchestrator.calls if c["target_state"] == SubscriptionState.DOWNGRADED]
        assert len(downgrade_calls) > 0

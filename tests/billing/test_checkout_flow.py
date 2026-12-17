"""
Test checkout flow - Milestone 1.

Tests the complete checkout flow from session creation to activation.
"""
import pytest
from uuid import uuid4
from datetime import datetime

pytestmark = pytest.mark.skip(reason="Track 12 Phase 12.0: Stripe removed")
pytest.skip("Track 12 Phase 12.0: Stripe removed", allow_module_level=True)

from api.billing.checkout import CheckoutService, PLAN_PRICE_IDS
from api.billing.stripe_client import StripeClient
from api.billing.models import StripeCustomer, CheckoutSession
from api.entitlements.models import PlanId
from api.persistence.stripe_repo import StripeRepository


class TestCheckoutFlow:
    """Test checkout flow."""
    
    @pytest.fixture
    def stripe_client(self, monkeypatch):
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
                session_id = f"cs_{uuid4().hex[:24]}"
                self.sessions[session_id] = {
                    "customer_id": customer_id,
                    "price_id": price_id,
                    "success_url": success_url,
                    "cancel_url": cancel_url,
                    "metadata": metadata,
                }
                return CheckoutSession(
                    session_id=session_id,
                    checkout_url=f"https://checkout.stripe.com/pay/{session_id}",
                    customer_id=customer_id,
                )
        
        return MockStripeClient()
    
    @pytest.fixture
    def stripe_repo(self):
        """Stripe repository."""
        return StripeRepository()
    
    @pytest.fixture
    def checkout_service(self, stripe_client, stripe_repo):
        """Checkout service."""
        return CheckoutService(stripe_client, stripe_repo)
    
    def test_create_checkout_new_customer(self, checkout_service, stripe_client, stripe_repo):
        """Test checkout with new customer."""
        user_id = uuid4()
        email = "test@example.com"
        plan_id = PlanId.PROFESSIONAL
        
        session = checkout_service.create_checkout_session(
            user_id=user_id,
            email=email,
            plan_id=plan_id,
            success_url="https://app.com/success",
            cancel_url="https://app.com/cancel",
        )
        
        # Verify session created
        assert session.session_id.startswith("cs_")
        assert session.checkout_url.startswith("https://checkout.stripe.com/pay/")
        
        # Verify customer created in Stripe
        assert session.customer_id in stripe_client.customers
        assert stripe_client.customers[session.customer_id]["email"] == email
        
        # Verify customer saved in repo
        customer = stripe_repo.get_customer_by_user_id(user_id)
        assert customer is not None
        assert customer.user_id == user_id
        assert customer.stripe_customer_id == session.customer_id
    
    def test_create_checkout_existing_customer(self, checkout_service, stripe_client, stripe_repo):
        """Test checkout with existing customer."""
        user_id = uuid4()
        email = "test@example.com"
        
        # Create customer first
        customer_id = stripe_client.create_customer(email, {"user_id": str(user_id)})
        customer = StripeCustomer(
            user_id=user_id,
            stripe_customer_id=customer_id,
            created_at=datetime.now(),
        )
        stripe_repo.save_customer(customer)
        
        # Create checkout
        session = checkout_service.create_checkout_session(
            user_id=user_id,
            email=email,
            plan_id=PlanId.STUDENT,
            success_url="https://app.com/success",
            cancel_url="https://app.com/cancel",
        )
        
        # Verify uses existing customer
        assert session.customer_id == customer_id
        
        # Verify no duplicate customer created
        assert len([c for c in stripe_client.customers if stripe_client.customers[c]["email"] == email]) == 1
    
    def test_create_checkout_invalid_plan(self, checkout_service):
        """Test checkout with invalid plan."""
        # Set up plan without price ID
        PLAN_PRICE_IDS.pop(PlanId.FREE, None)
        
        with pytest.raises(ValueError, match="No price configured for plan"):
            checkout_service.create_checkout_session(
                user_id=uuid4(),
                email="test@example.com",
                plan_id=PlanId.FREE,
                success_url="https://app.com/success",
                cancel_url="https://app.com/cancel",
            )

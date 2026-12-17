"""
Test credit refills - Milestone 1.

Tests credit refill logic for various scenarios.
"""
import pytest
from uuid import uuid4
from datetime import date, datetime

from api.billing.credits import CreditRefillService, PLAN_CREDITS
from api.billing.models import BillingFact, StripeEventType
from api.entitlements.models import PlanId, SubscriptionState
from api.persistence.billing_repo import BillingRepository


class TestCreditRefills:
    """Test credit refill logic."""
    
    @pytest.fixture
    def billing_repo(self):
        """Billing repository."""
        return BillingRepository()
    
    @pytest.fixture
    def credit_service(self, billing_repo):
        """Credit refill service."""
        return CreditRefillService(billing_repo)
    
    def test_refill_on_subscription_created(self, credit_service, billing_repo):
        """Test refill on subscription created."""
        user_id = uuid4()
        
        # Create initial state
        billing_repo.create_initial_state(user_id)
        
        # Create fact
        fact = BillingFact(
            event_id="evt_test",
            user_id=user_id,
            event_type=StripeEventType.CUSTOMER_SUBSCRIPTION_CREATED,
            stripe_subscription_id="sub_test",
            plan_id=PlanId.PROFESSIONAL,
            payment_succeeded=True,
            subscription_status="active",
            is_dispute=False,
            timestamp=datetime.now(),
        )
        
        # Should refill
        assert credit_service.should_refill(fact, SubscriptionState.TRIAL)
        
        # Execute refill
        new_balance = credit_service.execute_refill(
            user_id=user_id,
            plan_id=PlanId.PROFESSIONAL,
            is_new_subscription=True,
        )
        
        # Verify credits
        assert new_balance == PLAN_CREDITS[PlanId.PROFESSIONAL]
        
        # Verify in repo
        state = billing_repo.get_billing_state(user_id)
        assert state.credits_remaining == PLAN_CREDITS[PlanId.PROFESSIONAL]
        assert state.last_refill_date == date.today()
    
    def test_refill_on_payment_succeeded(self, credit_service, billing_repo):
        """Test refill on payment succeeded (renewal)."""
        user_id = uuid4()
        
        # Create state with some credits used
        billing_repo.create_initial_state(user_id)
        billing_repo.update_credits(user_id, 100, date.today())
        
        # Create fact
        fact = BillingFact(
            event_id="evt_test",
            user_id=user_id,
            event_type=StripeEventType.INVOICE_PAYMENT_SUCCEEDED,
            stripe_subscription_id="sub_test",
            plan_id=PlanId.STUDENT,
            payment_succeeded=True,
            subscription_status="active",
            is_dispute=False,
            timestamp=datetime.now(),
        )
        
        # Should refill
        assert credit_service.should_refill(fact, SubscriptionState.ACTIVE)
        
        # Execute refill
        new_balance = credit_service.execute_refill(
            user_id=user_id,
            plan_id=PlanId.STUDENT,
        )
        
        # Verify full refill
        assert new_balance == PLAN_CREDITS[PlanId.STUDENT]
    
    def test_no_refill_in_grace(self, credit_service, billing_repo):
        """Test no refill when in GRACE state."""
        user_id = uuid4()
        
        # Create fact
        fact = BillingFact(
            event_id="evt_test",
            user_id=user_id,
            event_type=StripeEventType.INVOICE_PAYMENT_SUCCEEDED,
            stripe_subscription_id="sub_test",
            plan_id=PlanId.PROFESSIONAL,
            payment_succeeded=True,
            subscription_status="active",
            is_dispute=False,
            timestamp=datetime.now(),
        )
        
        # Should NOT refill in GRACE
        assert not credit_service.should_refill(fact, SubscriptionState.GRACE)
    
    def test_no_refill_in_locked(self, credit_service, billing_repo):
        """Test no refill when in LOCKED state."""
        user_id = uuid4()
        
        # Create fact
        fact = BillingFact(
            event_id="evt_test",
            user_id=user_id,
            event_type=StripeEventType.INVOICE_PAYMENT_SUCCEEDED,
            stripe_subscription_id="sub_test",
            plan_id=PlanId.POWER,
            payment_succeeded=True,
            subscription_status="active",
            is_dispute=False,
            timestamp=datetime.now(),
        )
        
        # Should NOT refill in LOCKED
        assert not credit_service.should_refill(fact, SubscriptionState.LOCKED)
    
    def test_no_refill_on_payment_failed(self, credit_service):
        """Test no refill on payment failed."""
        user_id = uuid4()
        
        # Create fact
        fact = BillingFact(
            event_id="evt_test",
            user_id=user_id,
            event_type=StripeEventType.INVOICE_PAYMENT_FAILED,
            stripe_subscription_id="sub_test",
            plan_id=PlanId.PROFESSIONAL,
            payment_succeeded=False,
            subscription_status="past_due",
            is_dispute=False,
            timestamp=datetime.now(),
        )
        
        # Should NOT refill
        assert not credit_service.should_refill(fact, SubscriptionState.ACTIVE)
    
    def test_calculate_refill_amount(self, credit_service):
        """Test credit calculation for different plans — Track 22 V2 rates (12 credits/min STT)."""
        # FREE: 20 min/mo × 12 credits/min = 240
        assert credit_service.calculate_refill_amount(PlanId.FREE) == 240
        # STUDENT: 229 min/mo × 12 = 2745
        assert credit_service.calculate_refill_amount(PlanId.STUDENT) == 2745
        # PROFESSIONAL: 483 min/mo × 12 = 5796
        assert credit_service.calculate_refill_amount(PlanId.PROFESSIONAL) == 5796
        # POWER: 1936 min/mo × 12 = 23232
        assert credit_service.calculate_refill_amount(PlanId.POWER) == 23232

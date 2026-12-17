"""
Unit tests for BillingFactConsumer (Phase 5a.4).

Tests fact-to-transition mapping and orchestrator integration.
"""
import pytest
from unittest.mock import Mock, AsyncMock
from uuid import uuid4
from datetime import datetime, timezone

from api.jobs.billing_fact_consumer import BillingFactConsumer
from api.billing_boundary.models import BillingFact, BillingFactType
from api.entitlements.models import SubscriptionState
from api.jobs.transition_validator import Actor


@pytest.fixture
def mock_orchestrator():
    """Create mock orchestrator."""
    orchestrator = Mock()
    orchestrator.request_transition = Mock(return_value=Mock(status="success"))
    return orchestrator


@pytest.fixture
def consumer(mock_orchestrator):
    """Create consumer with mock orchestrator."""
    return BillingFactConsumer(orchestrator=mock_orchestrator)


def test_payment_succeeded_maps_to_active(consumer):
    """Test PAYMENT_SUCCEEDED → (ACTIVE, PLATFORM_BILLING)."""
    user_id = uuid4()
    fact = BillingFact(
        fact_id=uuid4(),
        fact_type=BillingFactType.PAYMENT_SUCCEEDED,
        user_id=user_id,
        external_event_id="evt_123",
        external_object_id="txn_123",
        source="PLATFORM_BILLING",
        occurred_at=datetime.now(timezone.utc),
        metadata={"platform": "android", "amount_cents": 999, "currency": "USD"}
    )
    
    transition = consumer._fact_to_transition(fact)
    
    assert transition is not None
    assert transition['target_state'] == SubscriptionState.ACTIVE
    assert transition['actor'] == Actor.PLATFORM_BILLING
    assert 'PAYMENT_SUCCEEDED' in transition['reason']


def test_subscription_created_maps_to_active(consumer):
    """Test SUBSCRIPTION_CREATED → (ACTIVE, PLATFORM_BILLING)."""
    fact = BillingFact(
        fact_id=uuid4(),
        fact_type=BillingFactType.SUBSCRIPTION_CREATED,
        user_id=uuid4(),
        external_event_id="evt_123",
        external_object_id="sub_123",
        source="PLATFORM_BILLING",
        occurred_at=datetime.now(timezone.utc),
        metadata={"platform": "ios", "amount_cents": 999, "currency": "USD"}
    )
    
    transition = consumer._fact_to_transition(fact)
    
    assert transition is not None
    assert transition['target_state'] == SubscriptionState.ACTIVE
    assert transition['actor'] == Actor.PLATFORM_BILLING


def test_subscription_renewed_maps_to_active(consumer):
    """Test SUBSCRIPTION_RENEWED → (ACTIVE, PLATFORM_BILLING)."""
    fact = BillingFact(
        fact_id=uuid4(),
        fact_type=BillingFactType.SUBSCRIPTION_RENEWED,
        user_id=uuid4(),
        external_event_id="evt_123",
        external_object_id="sub_123",
        source="PLATFORM_BILLING",
        occurred_at=datetime.now(timezone.utc),
        metadata={"platform": "android", "amount_cents": 999, "currency": "USD"}
    )
    
    transition = consumer._fact_to_transition(fact)
    
    assert transition is not None
    assert transition['target_state'] == SubscriptionState.ACTIVE
    assert transition['actor'] == Actor.PLATFORM_BILLING


def test_subscription_canceled_maps_to_downgraded_system(consumer):
    """Test SUBSCRIPTION_CANCELED → (DOWNGRADED, SYSTEM)."""
    fact = BillingFact(
        fact_id=uuid4(),
        fact_type=BillingFactType.SUBSCRIPTION_CANCELED,
        user_id=uuid4(),
        external_event_id="evt_123",
        external_object_id="sub_123",
        source="PLATFORM_BILLING",
        occurred_at=datetime.now(timezone.utc),
        metadata={"platform": "android"}
    )
    
    transition = consumer._fact_to_transition(fact)
    
    assert transition is not None
    assert transition['target_state'] == SubscriptionState.DOWNGRADED
    assert transition['actor'] == Actor.SYSTEM  # Business logic, not payment fact


def test_refund_issued_maps_to_locked_system(consumer):
    """Test REFUND_ISSUED → (LOCKED, SYSTEM)."""
    fact = BillingFact(
        fact_id=uuid4(),
        fact_type=BillingFactType.REFUND_ISSUED,
        user_id=uuid4(),
        external_event_id="evt_123",
        external_object_id="refund_123",
        source="PLATFORM_BILLING",
        occurred_at=datetime.now(timezone.utc),
        metadata={"platform": "ios", "amount_cents": 999, "currency": "USD"}
    )
    
    transition = consumer._fact_to_transition(fact)
    
    assert transition is not None
    assert transition['target_state'] == SubscriptionState.LOCKED
    assert transition['actor'] == Actor.SYSTEM  # Triggers abuse checks


def test_payment_failed_maps_to_grace(consumer):
    """Test PAYMENT_FAILED → (GRACE, PLATFORM_BILLING)."""
    fact = BillingFact(
        fact_id=uuid4(),
        fact_type=BillingFactType.PAYMENT_FAILED,
        user_id=uuid4(),
        external_event_id="evt_123",
        external_object_id="charge_123",
        source="PLATFORM_BILLING",
        occurred_at=datetime.now(timezone.utc),
        metadata={"platform": "android", "amount_cents": 999, "currency": "USD"}
    )
    
    transition = consumer._fact_to_transition(fact)
    
    assert transition is not None
    assert transition['target_state'] == SubscriptionState.GRACE
    assert transition['actor'] == Actor.PLATFORM_BILLING


def test_subscription_past_due_maps_to_grace(consumer):
    """Test SUBSCRIPTION_PAST_DUE → (GRACE, PLATFORM_BILLING)."""
    fact = BillingFact(
        fact_id=uuid4(),
        fact_type=BillingFactType.SUBSCRIPTION_PAST_DUE,
        user_id=uuid4(),
        external_event_id="evt_123",
        external_object_id="sub_123",
        source="PLATFORM_BILLING",
        occurred_at=datetime.now(timezone.utc),
        metadata={"platform": "ios"}
    )
    
    transition = consumer._fact_to_transition(fact)
    
    assert transition is not None
    assert transition['target_state'] == SubscriptionState.GRACE
    assert transition['actor'] == Actor.PLATFORM_BILLING


@pytest.mark.asyncio
async def test_consume_facts_calls_orchestrator(consumer, mock_orchestrator):
    """Test consume_facts() calls orchestrator with correct params."""
    user_id = uuid4()
    fact = BillingFact(
        fact_id=uuid4(),
        fact_type=BillingFactType.PAYMENT_SUCCEEDED,
        user_id=user_id,
        external_event_id="evt_123",
        external_object_id="txn_123",
        source="PLATFORM_BILLING",
        occurred_at=datetime.now(timezone.utc),
        metadata={"platform": "android", "amount_cents": 999, "currency": "USD"}
    )
    
    results = await consumer.consume_facts([fact])
    
    # Should call orchestrator once
    assert mock_orchestrator.request_transition.called
    assert len(results) == 1
    assert results[0]['fact_type'] == BillingFactType.PAYMENT_SUCCEEDED.value


@pytest.mark.asyncio
async def test_consume_multiple_facts(consumer, mock_orchestrator):
    """Test consuming multiple facts in sequence."""
    user_id = uuid4()
    facts = [
        BillingFact(
            fact_id=uuid4(),
            fact_type=BillingFactType.PAYMENT_SUCCEEDED,
            user_id=user_id,
            external_event_id="evt_123",
            external_object_id="txn_123",
            source="PLATFORM_BILLING",
            occurred_at=datetime.now(timezone.utc),
            metadata={"platform": "android", "amount_cents": 999, "currency": "USD"}
        ),
        BillingFact(
            fact_id=uuid4(),
            fact_type=BillingFactType.SUBSCRIPTION_CREATED,
            user_id=user_id,
            external_event_id="evt_124",
            external_object_id="sub_123",
            source="PLATFORM_BILLING",
            occurred_at=datetime.now(timezone.utc),
            metadata={"platform": "android", "product_id": "pro_monthly"}
        ),
    ]
    
    results = await consumer.consume_facts(facts)
    
    # Should call orchestrator twice (once per fact)
    assert mock_orchestrator.request_transition.call_count == 2
    assert len(results) == 2


@pytest.mark.asyncio
async def test_unrecognized_fact_type_skipped(consumer, mock_orchestrator):
    """Test unrecognized fact types are skipped (no orchestrator call)."""
    # Use INVOICE_UPCOMING which exists but isn't mapped to transition
    fact = BillingFact(
        fact_id=uuid4(),
        fact_type=BillingFactType.INVOICE_UPCOMING,  # Not mapped to transition
        user_id=uuid4(),
        external_event_id="evt_123",
        external_object_id="inv_123",
        source="PLATFORM_BILLING",
        occurred_at=datetime.now(timezone.utc),
        metadata={"platform": "android"}
    )
    
    results = await consumer.consume_facts([fact])
    
    # Should NOT call orchestrator (unrecognized fact type)
    assert not mock_orchestrator.request_transition.called
    assert len(results) == 0  # No result for unrecognized fact

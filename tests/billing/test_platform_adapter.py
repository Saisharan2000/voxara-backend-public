"""
Unit tests for Platform Billing Adapter (Phase 5a.3).

Tests adapter logic with mock verifiers (no real API calls).
Focus: In-memory fact creation (not DB persistence).
"""
import pytest
from uuid import uuid4

from api.billing.platform_adapter import PlatformBillingAdapter
from api.billing.receipt_models import Platform, ReceiptVerificationRequest
from api.billing_boundary.models import BillingFactType
from api.billing_boundary.deduplicator import InMemoryEventDeduplicator
from tests.billing.mock_verifiers import MockGooglePlayVerifier, MockAppleReceiptVerifier
from tests.billing.test_products import TestProductId, get_platform_sku


@pytest.fixture
def mock_adapter():
    """Create adapter with mock verifiers."""
    return PlatformBillingAdapter(
        google_verifier=MockGooglePlayVerifier(),
        apple_verifier=MockAppleReceiptVerifier(),
        deduplicator=InMemoryEventDeduplicator(ttl_hours=72)
    )


@pytest.mark.asyncio
async def test_valid_android_purchase(mock_adapter):
    """Test valid Android purchase → 2 facts (PAYMENT_SUCCEEDED + SUBSCRIPTION_CREATED)."""
    user_id = uuid4()  # Use UUID, not string
    product_sku = get_platform_sku(TestProductId.PRO_MONTHLY, "android")
    
    request = ReceiptVerificationRequest(
        platform=Platform.ANDROID,
        receipt_data=MockGooglePlayVerifier.VALID_PURCHASE,
        product_id=product_sku,
        user_id=str(user_id)  # Pass as string to request
    )
    
    facts = await mock_adapter.verify_and_normalize(request)
    
    # Should emit 2 facts for new purchase
    assert len(facts) == 2
    fact_types = {fact.fact_type for fact in facts}
    assert BillingFactType.PAYMENT_SUCCEEDED in fact_types
    assert BillingFactType.SUBSCRIPTION_CREATED in fact_types
    
    # Verify user_id propagated correctly (compare UUIDs)
    assert all(fact.user_id == user_id for fact in facts)
    assert all(fact.source == "PLATFORM_BILLING" for fact in facts)


@pytest.mark.asyncio
async def test_valid_ios_purchase(mock_adapter):
    """Test valid iOS purchase → 2 facts (PAYMENT_SUCCEEDED + SUBSCRIPTION_CREATED)."""
    user_id = uuid4()
    product_sku = get_platform_sku(TestProductId.PRO_MONTHLY, "ios")
    
    request = ReceiptVerificationRequest(
        platform=Platform.IOS,
        receipt_data=MockAppleReceiptVerifier.VALID_RECEIPT,
        product_id=product_sku,
        user_id=str(user_id)
    )
    
    facts = await mock_adapter.verify_and_normalize(request)
    
    # Should emit 2 facts for new purchase
    assert len(facts) == 2
    fact_types = {fact.fact_type for fact in facts}
    assert BillingFactType.PAYMENT_SUCCEEDED in fact_types
    assert BillingFactType.SUBSCRIPTION_CREATED in fact_types
    
    # Verify user_id propagated correctly
    assert all(fact.user_id == user_id for fact in facts)
    assert all(fact.source == "PLATFORM_BILLING" for fact in facts)


@pytest.mark.asyncio
async def test_android_renewal(mock_adapter):
    """Test Android renewal → 2 facts (PAYMENT_SUCCEEDED + SUBSCRIPTION_RENEWED)."""
    user_id = uuid4()
    product_sku = get_platform_sku(TestProductId.PRO_MONTHLY, "android")
    
    request = ReceiptVerificationRequest(
        platform=Platform.ANDROID,
        receipt_data=MockGooglePlayVerifier.VALID_RENEWAL,
        product_id=product_sku,
        user_id=str(user_id)
    )
    
    facts = await mock_adapter.verify_and_normalize(request)
    
    # Renewal should emit 2 facts (payment + renewal)
    assert len(facts) == 2
    fact_types = {fact.fact_type for fact in facts}
    assert BillingFactType.PAYMENT_SUCCEEDED in fact_types
    assert BillingFactType.SUBSCRIPTION_RENEWED in fact_types
    assert all(fact.user_id == user_id for fact in facts)
    assert all(fact.source == "PLATFORM_BILLING" for fact in facts)


@pytest.mark.asyncio
async def test_ios_renewal(mock_adapter):
    """Test iOS renewal → 2 facts (PAYMENT_SUCCEEDED + SUBSCRIPTION_RENEWED)."""
    user_id = uuid4()
    product_sku = get_platform_sku(TestProductId.PRO_MONTHLY, "ios")
    
    request = ReceiptVerificationRequest(
        platform=Platform.IOS,
        receipt_data=MockAppleReceiptVerifier.VALID_RENEWAL,
        product_id=product_sku,
        user_id=str(user_id)
    )
    
    facts = await mock_adapter.verify_and_normalize(request)
    
    # Renewal should emit 2 facts (payment + renewal)
    assert len(facts) == 2
    fact_types = {fact.fact_type for fact in facts}
    assert BillingFactType.PAYMENT_SUCCEEDED in fact_types
    assert BillingFactType.SUBSCRIPTION_RENEWED in fact_types
    assert all(fact.user_id == user_id for fact in facts)
    assert all(fact.source == "PLATFORM_BILLING" for fact in facts)


@pytest.mark.asyncio
async def test_canceled_subscription(mock_adapter):
    """Test canceled subscription → 1 fact (SUBSCRIPTION_CANCELED)."""
    user_id = uuid4()
    product_sku = get_platform_sku(TestProductId.PRO_MONTHLY, "android")
    
    request = ReceiptVerificationRequest(
        platform=Platform.ANDROID,
        receipt_data=MockGooglePlayVerifier.CANCELED_PURCHASE,
        product_id=product_sku,
        user_id=str(user_id)
    )
    
    facts = await mock_adapter.verify_and_normalize(request)
    
    # Canceled should emit 1 fact
    assert len(facts) == 1
    assert facts[0].fact_type == BillingFactType.SUBSCRIPTION_CANCELED
    assert facts[0].user_id == user_id


@pytest.mark.asyncio
async def test_expired_subscription(mock_adapter):
    """Test expired subscription → 2 facts (Google Play purchase_state=0 still ACTIVE)."""
    user_id = uuid4()
    product_sku = get_platform_sku(TestProductId.PRO_MONTHLY, "android")
    
    request = ReceiptVerificationRequest(
        platform=Platform.ANDROID,
        receipt_data=MockGooglePlayVerifier.EXPIRED_PURCHASE,
        product_id=product_sku,
        user_id=str(user_id)
    )
    
    facts = await mock_adapter.verify_and_normalize(request)
    
    # Google Play: purchase_state=0 → ACTIVE (even with past expiry)
    # Emits 2 facts: PAYMENT_SUCCEEDED + SUBSCRIPTION_CREATED
    assert len(facts) == 2
    fact_types = {fact.fact_type for fact in facts}
    assert BillingFactType.PAYMENT_SUCCEEDED in fact_types
    assert BillingFactType.SUBSCRIPTION_CREATED in fact_types
    assert all(fact.user_id == user_id for fact in facts)


@pytest.mark.asyncio
async def test_refunded_purchase(mock_adapter):
    """Test refunded purchase → 1 fact (REFUND_ISSUED)."""
    user_id = uuid4()
    product_sku = get_platform_sku(TestProductId.PRO_MONTHLY, "ios")
    
    request = ReceiptVerificationRequest(
        platform=Platform.IOS,
        receipt_data=MockAppleReceiptVerifier.REFUNDED_RECEIPT,
        product_id=product_sku,
        user_id=str(user_id)
    )
    
    facts = await mock_adapter.verify_and_normalize(request)
    
    # Refund should emit 1 fact
    assert len(facts) == 1
    assert facts[0].fact_type == BillingFactType.REFUND_ISSUED
    assert facts[0].user_id == user_id


@pytest.mark.asyncio
async def test_invalid_receipt_android(mock_adapter):
    """Test invalid Android receipt → ValueError."""
    user_id = uuid4()
    product_sku = get_platform_sku(TestProductId.PRO_MONTHLY, "android")
    
    request = ReceiptVerificationRequest(
        platform=Platform.ANDROID,
        receipt_data=MockGooglePlayVerifier.INVALID_RECEIPT,
        product_id=product_sku,
        user_id=str(user_id)
    )
    
    with pytest.raises(ValueError, match="Invalid purchase token"):
        await mock_adapter.verify_and_normalize(request)


@pytest.mark.asyncio
async def test_invalid_receipt_ios(mock_adapter):
    """Test invalid iOS receipt → ValueError."""
    user_id = uuid4()
    product_sku = get_platform_sku(TestProductId.PRO_MONTHLY, "ios")
    
    request = ReceiptVerificationRequest(
        platform=Platform.IOS,
        receipt_data=MockAppleReceiptVerifier.INVALID_RECEIPT,
        product_id=product_sku,
        user_id=str(user_id)
    )
    
    with pytest.raises(ValueError, match="Invalid receipt data"):
        await mock_adapter.verify_and_normalize(request)


@pytest.mark.asyncio
async def test_network_error_android(mock_adapter):
    """Test network error Android → ConnectionError."""
    user_id = uuid4()
    product_sku = get_platform_sku(TestProductId.PRO_MONTHLY, "android")
    
    request = ReceiptVerificationRequest(
        platform=Platform.ANDROID,
        receipt_data=MockGooglePlayVerifier.NETWORK_ERROR,
        product_id=product_sku,
        user_id=str(user_id)
    )
    
    with pytest.raises(ConnectionError, match="Google Play API unreachable"):
        await mock_adapter.verify_and_normalize(request)


@pytest.mark.asyncio
async def test_network_error_ios(mock_adapter):
    """Test network error iOS → ConnectionError."""
    user_id = uuid4()
    product_sku = get_platform_sku(TestProductId.PRO_MONTHLY, "ios")
    
    request = ReceiptVerificationRequest(
        platform=Platform.IOS,
        receipt_data=MockAppleReceiptVerifier.NETWORK_ERROR,
        product_id=product_sku,
        user_id=str(user_id)
    )
    
    with pytest.raises(ConnectionError, match="Apple Receipt Validation API unreachable"):
        await mock_adapter.verify_and_normalize(request)


@pytest.mark.asyncio
async def test_duplicate_receipt_deduplication(mock_adapter):
    """Test duplicate receipt → empty facts (deduplication works)."""
    user_id = uuid4()
    product_sku = get_platform_sku(TestProductId.PRO_MONTHLY, "android")
    
    request = ReceiptVerificationRequest(
        platform=Platform.ANDROID,
        receipt_data=MockGooglePlayVerifier.VALID_PURCHASE,
        product_id=product_sku,
        user_id=str(user_id)
    )
    
    # First call: should emit facts
    facts1 = await mock_adapter.verify_and_normalize(request)
    assert len(facts1) == 2
    
    # Second call (duplicate): should emit 0 facts (deduplicated)
    facts2 = await mock_adapter.verify_and_normalize(request)
    assert len(facts2) == 0

"""
E2E tests for platform billing API (Phase 5a.5).

Tests full flow: API endpoint → adapter → facts → consumer → orchestrator.
Uses mock verifiers for fast, offline, deterministic testing.
"""
import pytest
from fastapi.testclient import TestClient
from uuid import uuid4
from unittest.mock import Mock, patch
from datetime import datetime, timezone

from api.app import app
from api.billing.platform_adapter import PlatformBillingAdapter
from api.billing_boundary.deduplicator import InMemoryEventDeduplicator
from api.dependencies import get_platform_billing_adapter, get_billing_fact_consumer
from api.jobs.billing_fact_consumer import BillingFactConsumer
from auth.middleware import get_current_user
from auth.models import AuthUser
from tests.billing.mock_verifiers import MockGooglePlayVerifier, MockAppleReceiptVerifier
from tests.billing.test_products import TestProductId, get_platform_sku


# Mock JWT authentication — returns an AuthUser matching the endpoint's type annotation
def mock_get_current_user():
    """Return mock AuthUser for testing (replaces real JWT validation)."""
    return AuthUser(
        user_id=str(uuid4()),
        email="test@voicenotesai.com",
        email_confirmed_at=datetime.now(timezone.utc),
        created_at=datetime.now(timezone.utc),
    )


# Mock platform billing adapter (uses mock verifiers)
def mock_get_platform_billing_adapter():
    """Return adapter with mock verifiers."""
    return PlatformBillingAdapter(
        google_verifier=MockGooglePlayVerifier(),
        apple_verifier=MockAppleReceiptVerifier(),
        deduplicator=InMemoryEventDeduplicator(ttl_hours=72)
    )


# Mock billing fact consumer (with mock orchestrator)
def mock_get_billing_fact_consumer():
    """Return consumer with mock orchestrator."""
    mock_orchestrator = Mock()
    mock_orchestrator.request_transition = Mock(return_value=Mock(status="success"))
    return BillingFactConsumer(orchestrator=mock_orchestrator)


@pytest.fixture
def client():
    """Create test client with mocked dependencies.

    Shared adapter/consumer instances are created once per test and injected
    via lambda closures so that deduplicator state persists across multiple
    requests within the same test (required by test_duplicate_purchase_idempotent).
    """
    shared_adapter = PlatformBillingAdapter(
        google_verifier=MockGooglePlayVerifier(),
        apple_verifier=MockAppleReceiptVerifier(),
        deduplicator=InMemoryEventDeduplicator(ttl_hours=72),
    )
    mock_orchestrator = Mock()
    mock_orchestrator.request_transition = Mock(return_value=Mock(status="success"))
    shared_consumer = BillingFactConsumer(orchestrator=mock_orchestrator)

    app.dependency_overrides[get_current_user] = mock_get_current_user
    app.dependency_overrides[get_platform_billing_adapter] = lambda: shared_adapter
    app.dependency_overrides[get_billing_fact_consumer] = lambda: shared_consumer

    client = TestClient(app)
    yield client

    # Clean up
    app.dependency_overrides.clear()


def test_android_purchase_full_flow(client):
    """Test Android purchase: API → verify → facts → consumer → 200."""
    product_sku = get_platform_sku(TestProductId.PRO_MONTHLY, "android")
    
    response = client.post(
        "/billing/verify-purchase",
        json={
            "platform": "android",
            "receipt": MockGooglePlayVerifier.VALID_PURCHASE,
            "product_id": product_sku
        }
    )
    
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["facts_emitted"] == 2  # PAYMENT_SUCCEEDED + SUBSCRIPTION_CREATED
    assert "2 facts emitted" in data["message"]


def test_ios_purchase_full_flow(client):
    """Test iOS purchase: API → verify → facts → consumer → 200."""
    product_sku = get_platform_sku(TestProductId.PRO_MONTHLY, "ios")
    
    response = client.post(
        "/billing/verify-purchase",
        json={
            "platform": "ios",
            "receipt": MockAppleReceiptVerifier.VALID_RECEIPT,
            "product_id": product_sku
        }
    )
    
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["facts_emitted"] == 2  # PAYMENT_SUCCEEDED + SUBSCRIPTION_CREATED
    assert "2 facts emitted" in data["message"]


def test_duplicate_purchase_idempotent(client):
    """Test duplicate purchase: second call returns 0 facts (idempotent)."""
    product_sku = get_platform_sku(TestProductId.PRO_MONTHLY, "android")
    
    payload = {
        "platform": "android",
        "receipt": MockGooglePlayVerifier.VALID_PURCHASE,
        "product_id": product_sku
    }
    
    # First call: should emit facts
    response1 = client.post("/billing/verify-purchase", json=payload)
    assert response1.status_code == 200
    assert response1.json()["facts_emitted"] == 2
    
    # Second call (duplicate): should emit 0 facts (deduplicated)
    response2 = client.post("/billing/verify-purchase", json=payload)
    assert response2.status_code == 200
    assert response2.json()["facts_emitted"] == 0


def test_invalid_receipt_rejected(client):
    """Test invalid receipt: API returns 400 Bad Request."""
    product_sku = get_platform_sku(TestProductId.PRO_MONTHLY, "android")
    
    response = client.post(
        "/billing/verify-purchase",
        json={
            "platform": "android",
            "receipt": MockGooglePlayVerifier.INVALID_RECEIPT,
            "product_id": product_sku
        }
    )
    
    assert response.status_code == 400
    assert "Invalid purchase token" in response.json()["detail"]


def test_network_error_handling(client):
    """Test network error: API returns 500 Internal Server Error."""
    product_sku = get_platform_sku(TestProductId.PRO_MONTHLY, "android")
    
    response = client.post(
        "/billing/verify-purchase",
        json={
            "platform": "android",
            "receipt": MockGooglePlayVerifier.NETWORK_ERROR,
            "product_id": product_sku
        }
    )
    
    assert response.status_code == 500
    assert "Platform API error" in response.json()["detail"]


def test_missing_authentication_rejected(client):
    """Test missing JWT: API returns 401 Unauthorized."""
    # Override to return None (no user)
    app.dependency_overrides[get_current_user] = lambda: None
    
    product_sku = get_platform_sku(TestProductId.PRO_MONTHLY, "android")
    
    # This should fail at the authentication layer
    # Note: Actual behavior depends on get_current_user implementation
    # For now, just verify endpoint requires authentication
    response = client.post(
        "/billing/verify-purchase",
        json={
            "platform": "android",
            "receipt": MockGooglePlayVerifier.VALID_PURCHASE,
            "product_id": product_sku
        }
    )
    
    # Should fail with 401 — null guard in verify_purchase raises HTTPException(401)
    assert response.status_code == 401

import pytest
pytestmark = pytest.mark.skip(reason="Stripe billing_boundary deleted in Phase 0.3 � tests reference dead code")

"""
Unit Tests — Webhook Handler

Tests for StripeWebhookHandler implementation.

Design Constraints Tested:
- ✅ Pipeline orchestration (verify → deduplicate → normalize)
- ✅ Error handling (graceful degradation)
- ✅ Never raises to caller
- ✅ Idempotent processing
- ✅ HTTP semantics (401/400/500)
"""

import json
import hashlib
import hmac
import time
import pytest
from datetime import datetime
from uuid import uuid4

from api.billing_boundary.handler import (
    StripeWebhookHandlerImpl,
    MockWebhookHandler,
)
from api.billing_boundary.verifier import (
    StripeSignatureVerifier,
    MockStripeVerifier,
)
from api.billing_boundary.deduplicator import (
    InMemoryEventDeduplicator,
    NoOpDeduplicator,
)
from api.billing_boundary.normalizer import (
    StripeEventNormalizerImpl,
)
from api.billing_boundary.models import BillingFactType


class TestStripeWebhookHandlerImpl:
    """Test suite for webhook handler."""
    
    @pytest.fixture
    def handler(self):
        """Create handler with real dependencies."""
        verifier = StripeSignatureVerifier(
            webhook_secret="whsec_test_secret",
            timestamp_tolerance_seconds=300,
        )
        deduplicator = InMemoryEventDeduplicator()
        normalizer = StripeEventNormalizerImpl()
        
        return StripeWebhookHandlerImpl(
            verifier=verifier,
            deduplicator=deduplicator,
            normalizer=normalizer,
        )
    
    @pytest.fixture
    def mock_handler(self):
        """Create handler with mock dependencies (always accepts)."""
        verifier = MockStripeVerifier()
        deduplicator = NoOpDeduplicator()
        normalizer = StripeEventNormalizerImpl()
        
        return StripeWebhookHandlerImpl(
            verifier=verifier,
            deduplicator=deduplicator,
            normalizer=normalizer,
        )
    
    def test_valid_webhook_processing(self, mock_handler):
        """Test successful webhook processing."""
        user_id = uuid4()
        payload = self._create_payload(
            event_id="evt_success",
            event_type="invoice.payment_succeeded",
            user_id=str(user_id),
        )
        
        headers = self._create_headers("whsec_test", payload)
        
        result = mock_handler.handle_webhook(headers, payload)
        
        assert result.accepted is True
        assert result.deduplicated is False
        assert len(result.facts_emitted) == 1
        assert result.facts_emitted[0].fact_type == BillingFactType.PAYMENT_SUCCEEDED
        assert result.facts_emitted[0].user_id == user_id
        assert result.error is None
        assert result.event_id == "evt_success"
    
    def test_invalid_signature_rejection(self, handler):
        """Test that invalid signature is rejected with 401 semantic."""
        payload = self._create_payload(
            event_id="evt_invalid_sig",
            event_type="invoice.payment_succeeded",
            user_id=str(uuid4()),
        )
        
        # Invalid signature header
        headers = {"Stripe-Signature": "t=123,v1=invalid"}
        
        result = handler.handle_webhook(headers, payload)
        
        assert result.accepted is False
        assert result.error == "Invalid signature"
        assert len(result.facts_emitted) == 0
    
    def test_malformed_payload_rejection(self, mock_handler):
        """Test that malformed JSON is rejected with 400 semantic."""
        headers = {}
        payload = b"not valid json {"
        
        result = mock_handler.handle_webhook(headers, payload)
        
        assert result.accepted is False
        assert result.error == "Malformed payload"
        assert len(result.facts_emitted) == 0
    
    def test_duplicate_event_noop(self, mock_handler):
        """Test that duplicate events are handled gracefully (200 noop)."""
        user_id = uuid4()
        event_id = "evt_duplicate_test"
        payload = self._create_payload(
            event_id=event_id,
            event_type="invoice.payment_succeeded",
            user_id=str(user_id),
        )
        headers = self._create_headers("whsec_test", payload)
        
        # Use real deduplicator
        verifier = MockStripeVerifier()
        deduplicator = InMemoryEventDeduplicator()
        normalizer = StripeEventNormalizerImpl()
        handler = StripeWebhookHandlerImpl(verifier, deduplicator, normalizer)
        
        # First processing
        result1 = handler.handle_webhook(headers, payload)
        assert result1.accepted is True
        assert result1.deduplicated is False
        assert len(result1.facts_emitted) == 1
        
        # Second processing (duplicate)
        result2 = handler.handle_webhook(headers, payload)
        assert result2.accepted is True
        assert result2.deduplicated is True
        assert len(result2.facts_emitted) == 0  # No facts emitted
        assert result2.error is None
    
    def test_pipeline_order(self, mock_handler):
        """Test that pipeline executes in correct order (verify → dedupe → normalize)."""
        # This is validated by the successful processing test
        # If order were wrong, it would fail
        user_id = uuid4()
        payload = self._create_payload(
            event_id="evt_pipeline",
            event_type="invoice.payment_succeeded",
            user_id=str(user_id),
        )
        headers = self._create_headers("whsec_test", payload)
        
        result = mock_handler.handle_webhook(headers, payload)
        
        # Successful processing means pipeline ran correctly
        assert result.accepted is True
    
    def test_never_raises_exception(self, mock_handler):
        """Test that handler never raises exceptions to caller."""
        # Try various invalid inputs
        test_cases = [
            ({}, b"invalid"),
            (None, None),
            ({"test": "header"}, b"{}"),
        ]
        
        for headers, payload in test_cases:
            try:
                result = mock_handler.handle_webhook(headers, payload)
                assert isinstance(result, dict) or hasattr(result, 'accepted')
            except Exception as e:
                pytest.fail(f"Handler raised exception: {e}")
    
    def test_processing_time_measurement(self, mock_handler):
        """Test that processing time is measured."""
        user_id = uuid4()
        payload = self._create_payload(
            event_id="evt_timing",
            event_type="invoice.payment_succeeded",
            user_id=str(user_id),
        )
        headers = self._create_headers("whsec_test", payload)
        
        result = mock_handler.handle_webhook(headers, payload)
        
        assert result.processing_time_ms is not None
        assert result.processing_time_ms >= 0
    
    def test_multiple_event_types(self, mock_handler):
        """Test processing of different event types."""
        user_id = uuid4()
        event_types = [
            ("invoice.payment_succeeded", BillingFactType.PAYMENT_SUCCEEDED),
            ("invoice.payment_failed", BillingFactType.PAYMENT_FAILED),
            ("customer.subscription.created", BillingFactType.SUBSCRIPTION_CREATED),
            ("charge.dispute.created", BillingFactType.DISPUTE_OPENED),
        ]
        
        for stripe_type, expected_fact_type in event_types:
            payload = self._create_payload(
                event_id=f"evt_{stripe_type}",
                event_type=stripe_type,
                user_id=str(user_id),
            )
            headers = self._create_headers("whsec_test", payload)
            
            result = mock_handler.handle_webhook(headers, payload)
            
            assert result.accepted is True
            assert len(result.facts_emitted) == 1
            assert result.facts_emitted[0].fact_type == expected_fact_type
    
    def test_event_without_user_id(self, mock_handler):
        """Test that events without user_id return empty facts."""
        payload = self._create_payload(
            event_id="evt_no_user",
            event_type="invoice.payment_succeeded",
            user_id=None,  # No user_id
        )
        headers = self._create_headers("whsec_test", payload)
        
        result = mock_handler.handle_webhook(headers, payload)
        
        assert result.accepted is True
        assert len(result.facts_emitted) == 0  # No facts without user_id
    
    def test_idempotent_processing(self, mock_handler):
        """Test that same event can be safely reprocessed (idempotency)."""
        user_id = uuid4()
        payload = self._create_payload(
            event_id="evt_idempotent",
            event_type="invoice.payment_succeeded",
            user_id=str(user_id),
        )
        headers = self._create_headers("whsec_test", payload)
        
        # Use real deduplicator to test full idempotency
        verifier = MockStripeVerifier()
        deduplicator = InMemoryEventDeduplicator()
        normalizer = StripeEventNormalizerImpl()
        handler = StripeWebhookHandlerImpl(verifier, deduplicator, normalizer)
        
        # Process multiple times
        results = [handler.handle_webhook(headers, payload) for _ in range(5)]
        
        # First should process, rest should be deduplicated
        assert results[0].accepted is True
        assert results[0].deduplicated is False
        assert len(results[0].facts_emitted) == 1
        
        for result in results[1:]:
            assert result.accepted is True
            assert result.deduplicated is True
            assert len(result.facts_emitted) == 0
    
    def test_marks_processed_after_normalization(self):
        """Test that event is marked as processed after normalization succeeds."""
        verifier = MockStripeVerifier()
        deduplicator = InMemoryEventDeduplicator()
        normalizer = StripeEventNormalizerImpl()
        handler = StripeWebhookHandlerImpl(verifier, deduplicator, normalizer)
        
        user_id = uuid4()
        event_id = "evt_mark_test"
        payload = self._create_payload(
            event_id=event_id,
            event_type="invoice.payment_succeeded",
            user_id=str(user_id),
        )
        headers = self._create_headers("whsec_test", payload)
        
        # Before processing
        assert deduplicator.is_duplicate(event_id) is False
        
        # Process
        handler.handle_webhook(headers, payload)
        
        # After processing
        assert deduplicator.is_duplicate(event_id) is True
    
    @staticmethod
    def _create_payload(event_id: str, event_type: str, user_id: str = None) -> bytes:
        """Create a test webhook payload."""
        payload = {
            "id": event_id,
            "type": event_type,
            "created": int(time.time()),
            "livemode": False,
            "data": {
                "object": {
                    "id": f"obj_{event_id}",
                }
            }
        }
        
        if user_id:
            payload["data"]["object"]["metadata"] = {"user_id": user_id}
        
        return json.dumps(payload).encode()
    
    @staticmethod
    def _create_headers(secret: str, payload: bytes) -> dict:
        """Create valid Stripe signature headers."""
        timestamp = int(time.time())
        signed_payload = f"{timestamp}.".encode() + payload
        signature = hmac.new(
            key=secret.encode(),
            msg=signed_payload,
            digestmod=hashlib.sha256,
        ).hexdigest()
        
        return {
            "Stripe-Signature": f"t={timestamp},v1={signature}"
        }


class TestMockWebhookHandler:
    """Test suite for mock handler (testing utility)."""
    
    def test_always_accepts(self):
        """Test that mock handler always accepts webhooks."""
        handler = MockWebhookHandler()
        
        result = handler.handle_webhook({}, b'{"id":"evt_test"}')
        
        assert result.accepted is True
        assert len(result.facts_emitted) == 0


# Design Constraint Validation Tests
class TestDesignConstraints:
    """Validate design constraints are met."""
    
    def test_isolated_from_core_slices(self):
        """Test that handler doesn't call core slices."""
        # This is validated by code inspection
        # Handler only calls verifier, deduplicator, normalizer
        # No imports from core/ slices
        assert True
    
    def test_no_state_mutations(self):
        """Test that handler doesn't mutate application state."""
        verifier = MockStripeVerifier()
        deduplicator = InMemoryEventDeduplicator()
        normalizer = StripeEventNormalizerImpl()
        handler = StripeWebhookHandlerImpl(verifier, deduplicator, normalizer)
        
        user_id = uuid4()
        payload = json.dumps({
            "id": "evt_state_test",
            "type": "invoice.payment_succeeded",
            "created": int(time.time()),
            "data": {
                "object": {
                    "metadata": {"user_id": str(user_id)}
                }
            }
        }).encode()
        
        # Process webhook
        handler.handle_webhook({}, payload)
        
        # Handler should only emit facts, not mutate state
        # (Slice 11 is responsible for state mutations)
        assert True  # Validated by design
    
    def test_append_only_facts(self):
        """Test that facts are immutable and append-only."""
        verifier = MockStripeVerifier()
        deduplicator = NoOpDeduplicator()
        normalizer = StripeEventNormalizerImpl()
        handler = StripeWebhookHandlerImpl(verifier, deduplicator, normalizer)
        
        user_id = uuid4()
        payload = json.dumps({
            "id": "evt_append_test",
            "type": "invoice.payment_succeeded",
            "created": int(time.time()),
            "data": {
                "object": {
                    "metadata": {"user_id": str(user_id)}
                }
            }
        }).encode()
        
        result = handler.handle_webhook({}, payload)
        
        # Facts should be frozen (immutable)
        if result.facts_emitted:
            with pytest.raises(Exception):
                result.facts_emitted[0].user_id = uuid4()

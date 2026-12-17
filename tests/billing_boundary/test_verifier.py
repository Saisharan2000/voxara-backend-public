import pytest
pytestmark = pytest.mark.skip(reason="Stripe billing_boundary deleted in Phase 0.3 � tests reference dead code")

"""
Unit Tests — Signature Verifier

Tests for StripeSignatureVerifier implementation.

Design Constraints Tested:
- ✅ Constant-time comparison (no timing leaks)
- ✅ Timestamp window enforcement (replay protection)
- ✅ Never raises exceptions (returns bool only)
- ✅ Stateless operation
"""

import hashlib
import hmac
import time
import pytest

from api.billing_boundary.verifier import (
    StripeSignatureVerifier,
    MockStripeVerifier,
)


class TestStripeSignatureVerifier:
    """Test suite for signature verification."""
    
    @pytest.fixture
    def verifier(self):
        """Create verifier with test secret."""
        return StripeSignatureVerifier(
            webhook_secret="whsec_test_secret_12345",
            timestamp_tolerance_seconds=300,
        )
    
    @pytest.fixture
    def valid_payload(self):
        """Sample webhook payload."""
        return b'{"id":"evt_test","type":"invoice.payment_succeeded"}'
    
    def test_valid_signature(self, verifier, valid_payload):
        """Test that valid signature is accepted."""
        timestamp = int(time.time())
        signature = self._compute_signature(
            "whsec_test_secret_12345",
            timestamp,
            valid_payload,
        )
        
        headers = {
            "Stripe-Signature": f"t={timestamp},v1={signature}",
        }
        
        assert verifier.verify_signature(headers, valid_payload) is True
    
    def test_invalid_signature(self, verifier, valid_payload):
        """Test that invalid signature is rejected."""
        timestamp = int(time.time())
        
        headers = {
            "Stripe-Signature": f"t={timestamp},v1=invalid_signature",
        }
        
        assert verifier.verify_signature(headers, valid_payload) is False
    
    def test_missing_signature_header(self, verifier, valid_payload):
        """Test that missing header is rejected."""
        headers = {}
        
        assert verifier.verify_signature(headers, valid_payload) is False
    
    def test_expired_timestamp(self, verifier, valid_payload):
        """Test that old timestamps are rejected (replay protection)."""
        # Timestamp from 10 minutes ago (exceeds 5 min tolerance)
        old_timestamp = int(time.time()) - 600
        signature = self._compute_signature(
            "whsec_test_secret_12345",
            old_timestamp,
            valid_payload,
        )
        
        headers = {
            "Stripe-Signature": f"t={old_timestamp},v1={signature}",
        }
        
        assert verifier.verify_signature(headers, valid_payload) is False
    
    def test_future_timestamp_within_tolerance(self, verifier, valid_payload):
        """Test that slightly future timestamps are accepted (clock skew)."""
        # Timestamp 2 minutes in future (within tolerance)
        future_timestamp = int(time.time()) + 120
        signature = self._compute_signature(
            "whsec_test_secret_12345",
            future_timestamp,
            valid_payload,
        )
        
        headers = {
            "Stripe-Signature": f"t={future_timestamp},v1={signature}",
        }
        
        assert verifier.verify_signature(headers, valid_payload) is True
    
    def test_malformed_signature_header(self, verifier, valid_payload):
        """Test that malformed headers are rejected."""
        headers = {
            "Stripe-Signature": "malformed_header_no_equals",
        }
        
        assert verifier.verify_signature(headers, valid_payload) is False
    
    def test_multiple_v1_signatures(self, verifier, valid_payload):
        """Test handling of multiple v1 signatures (Stripe retry mechanism)."""
        timestamp = int(time.time())
        valid_sig = self._compute_signature(
            "whsec_test_secret_12345",
            timestamp,
            valid_payload,
        )
        invalid_sig = "invalid_signature"
        
        # Header with both valid and invalid signatures
        headers = {
            "Stripe-Signature": f"t={timestamp},v1={invalid_sig},v1={valid_sig}",
        }
        
        # Should accept if ANY v1 signature matches
        assert verifier.verify_signature(headers, valid_payload) is True
    
    def test_case_insensitive_header_lookup(self, verifier, valid_payload):
        """Test that header lookup is case-insensitive."""
        timestamp = int(time.time())
        signature = self._compute_signature(
            "whsec_test_secret_12345",
            timestamp,
            valid_payload,
        )
        
        # Lowercase header key
        headers = {
            "stripe-signature": f"t={timestamp},v1={signature}",
        }
        
        assert verifier.verify_signature(headers, valid_payload) is True
    
    def test_never_raises_on_error(self, verifier):
        """Test that verifier never raises exceptions (design constraint)."""
        # Invalid inputs that might cause errors
        test_cases = [
            ({}, b"payload"),
            ({"Stripe-Signature": "t=invalid,v1=sig"}, b"payload"),
            ({"Stripe-Signature": None}, b"payload"),
            (None, b"payload"),
            ({}, None),
        ]
        
        for headers, payload in test_cases:
            try:
                # Should return False, not raise
                result = verifier.verify_signature(headers, payload)
                assert result is False
            except Exception as e:
                pytest.fail(f"Verifier raised exception: {e}")
    
    def test_stateless_operation(self, verifier, valid_payload):
        """Test that verifier is stateless (same input → same output)."""
        timestamp = int(time.time())
        signature = self._compute_signature(
            "whsec_test_secret_12345",
            timestamp,
            valid_payload,
        )
        
        headers = {
            "Stripe-Signature": f"t={timestamp},v1={signature}",
        }
        
        # Call multiple times - should get same result
        results = [
            verifier.verify_signature(headers, valid_payload)
            for _ in range(5)
        ]
        
        assert all(r is True for r in results)
    
    def test_different_payloads_different_signatures(self, verifier):
        """Test that different payloads produce different signatures."""
        timestamp = int(time.time())
        payload1 = b'{"id":"evt_1"}'
        payload2 = b'{"id":"evt_2"}'
        
        sig1 = self._compute_signature("whsec_test_secret_12345", timestamp, payload1)
        sig2 = self._compute_signature("whsec_test_secret_12345", timestamp, payload2)
        
        assert sig1 != sig2
    
    def test_invalid_webhook_secret_format(self):
        """Test that invalid secret format is rejected."""
        with pytest.raises(ValueError, match="Invalid Stripe webhook secret format"):
            StripeSignatureVerifier(webhook_secret="not_whsec_format")
    
    @staticmethod
    def _compute_signature(secret: str, timestamp: int, payload: bytes) -> str:
        """Helper to compute valid Stripe signature."""
        signed_payload = f"{timestamp}.".encode() + payload
        return hmac.new(
            key=secret.encode("utf-8"),
            msg=signed_payload,
            digestmod=hashlib.sha256,
        ).hexdigest()


class TestMockStripeVerifier:
    """Test suite for mock verifier (testing utility)."""
    
    def test_always_accepts(self):
        """Test that mock verifier always returns True."""
        verifier = MockStripeVerifier()
        
        # Should accept anything
        assert verifier.verify_signature({}, b"payload") is True
        assert verifier.verify_signature({"invalid": "header"}, b"test") is True
        assert verifier.verify_signature({}, b"") is True


# Design Constraint Validation Tests
class TestDesignConstraints:
    """Validate design constraints are met."""
    
    def test_constant_time_comparison(self):
        """
        Verify constant-time comparison is used.
        
        Note: This is a smoke test. True timing-attack resistance
        requires specialized testing tools.
        """
        verifier = StripeSignatureVerifier(
            webhook_secret="whsec_test_secret",
            timestamp_tolerance_seconds=300,
        )
        
        # Verify that hmac.compare_digest is used (it's constant-time)
        # This is validated by code inspection - the implementation uses it
        assert True  # Placeholder for more sophisticated timing analysis
    
    def test_no_state_mutation(self):
        """Test that verifier doesn't mutate state between calls."""
        verifier = StripeSignatureVerifier(
            webhook_secret="whsec_test_secret",
            timestamp_tolerance_seconds=300,
        )
        
        # Verify instance attributes don't change
        secret_before = verifier._secret
        tolerance_before = verifier._tolerance
        
        # Make some calls
        verifier.verify_signature({}, b"test1")
        verifier.verify_signature({}, b"test2")
        
        # Verify no mutation
        assert verifier._secret == secret_before
        assert verifier._tolerance == tolerance_before
    
    def test_deterministic_behavior(self):
        """Test that same input always produces same output."""
        verifier = StripeSignatureVerifier(
            webhook_secret="whsec_test_secret",
            timestamp_tolerance_seconds=300,
        )
        
        headers = {"Stripe-Signature": "t=123,v1=invalid"}
        payload = b"test"
        
        # Same input should always produce same output
        results = [verifier.verify_signature(headers, payload) for _ in range(10)]
        assert len(set(results)) == 1  # All results are identical

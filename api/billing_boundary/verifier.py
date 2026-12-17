"""
Slice 12 — Webhook Signature Verifier Implementation

Implements StripeWebhookVerifier protocol with cryptographic signature validation.

Safety:
- Constant-time comparison (prevents timing attacks)
- Timestamp window enforcement (prevents replay attacks)
- No exceptions (returns bool only)
- Stateless operation
"""

import hashlib
import hmac
import time
from typing import Optional

from .interface import StripeWebhookVerifier


class StripeSignatureVerifier(StripeWebhookVerifier):
    """
    Production-grade Stripe webhook signature verifier.
    
    Implements Stripe's signature verification spec:
    https://stripe.com/docs/webhooks/signatures
    
    Security Features:
    - HMAC-SHA256 signature validation
    - Constant-time comparison
    - Timestamp tolerance window
    - Replay attack prevention
    """
    
    def __init__(
        self,
        webhook_secret: str,
        timestamp_tolerance_seconds: int = 300,  # 5 minutes
    ):
        """
        Initialize verifier.
        
        Args:
            webhook_secret: Stripe webhook signing secret (whsec_...)
            timestamp_tolerance_seconds: Max age of webhook (default 5 min)
        """
        if not webhook_secret or not webhook_secret.startswith("whsec_"):
            raise ValueError("Invalid Stripe webhook secret format")
        
        self._secret = webhook_secret
        self._tolerance = timestamp_tolerance_seconds
    
    def verify_signature(
        self,
        headers: dict[str, str],
        payload: bytes,
    ) -> bool:
        """
        Verify Stripe webhook signature.
        
        Stripe Signature Format:
            Stripe-Signature: t=1234567890,v1=signature_hash,v0=legacy_hash
        
        Args:
            headers: HTTP request headers (case-insensitive keys)
            payload: Raw request body (must be bytes, not parsed JSON)
        
        Returns:
            True if signature valid and timestamp within tolerance
            False otherwise (never raises)
        """
        try:
            # Extract signature header (case-insensitive)
            sig_header = self._get_signature_header(headers)
            if not sig_header:
                return False
            
            # Parse signature components
            timestamp, signatures = self._parse_signature_header(sig_header)
            if timestamp is None or not signatures:
                return False
            
            # Check timestamp tolerance (prevent replay attacks)
            if not self._is_timestamp_valid(timestamp):
                return False
            
            # Compute expected signature
            expected_sig = self._compute_signature(timestamp, payload)
            
            # Constant-time comparison (prevent timing attacks)
            return self._compare_signatures(expected_sig, signatures)
        
        except Exception:
            # Never raise - always return False on any error
            return False
    
    def _get_signature_header(self, headers: dict[str, str]) -> Optional[str]:
        """Extract Stripe-Signature header (case-insensitive)."""
        for key, value in headers.items():
            if key.lower() == "stripe-signature":
                return value
        return None
    
    def _parse_signature_header(self, sig_header: str) -> tuple[Optional[int], list[str]]:
        """
        Parse Stripe signature header.
        
        Format: t=1234567890,v1=hash1,v1=hash2,v0=legacy
        
        Returns:
            (timestamp, [v1_signatures])
        """
        timestamp = None
        signatures = []
        
        for item in sig_header.split(","):
            item = item.strip()
            if "=" not in item:
                continue
            
            key, value = item.split("=", 1)
            
            if key == "t":
                try:
                    timestamp = int(value)
                except (ValueError, TypeError):
                    return None, []
            
            elif key == "v1":
                signatures.append(value)
        
        return timestamp, signatures
    
    def _is_timestamp_valid(self, timestamp: int) -> bool:
        """
        Check if timestamp is within tolerance window.
        
        Prevents replay attacks by rejecting old webhooks.
        """
        current_time = int(time.time())
        time_diff = abs(current_time - timestamp)
        return time_diff <= self._tolerance
    
    def _compute_signature(self, timestamp: int, payload: bytes) -> str:
        """
        Compute expected HMAC-SHA256 signature.
        
        Stripe's signing scheme:
            signed_payload = timestamp.payload
            signature = HMAC_SHA256(secret, signed_payload)
        """
        signed_payload = f"{timestamp}.".encode() + payload
        
        signature = hmac.new(
            key=self._secret.encode("utf-8"),
            msg=signed_payload,
            digestmod=hashlib.sha256,
        ).hexdigest()
        
        return signature
    
    def _compare_signatures(self, expected: str, candidates: list[str]) -> bool:
        """
        Constant-time signature comparison.
        
        Compares expected signature against all v1 signatures in header.
        Uses hmac.compare_digest for timing-attack resistance.
        
        Args:
            expected: Computed signature
            candidates: v1 signatures from header
        
        Returns:
            True if any candidate matches expected
        """
        for candidate in candidates:
            # Constant-time comparison
            if hmac.compare_digest(expected, candidate):
                return True
        
        return False


class MockStripeVerifier(StripeWebhookVerifier):
    """
    Test-only verifier that accepts all webhooks.
    
    ⚠️ NEVER USE IN PRODUCTION
    
    For testing only. Always returns True.
    """
    
    def verify_signature(
        self,
        headers: dict[str, str],
        payload: bytes,
    ) -> bool:
        """Accept all webhooks (test mode only)."""
        return True

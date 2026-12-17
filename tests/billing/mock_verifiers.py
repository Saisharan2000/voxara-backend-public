"""
Mock verifiers for platform billing tests (Phase 5a.1).

These mocks enable fast, offline, deterministic testing without calling
real Google Play or Apple APIs. Critical for CI/CD pipelines.
"""
from typing import Optional
from datetime import datetime, timedelta, timezone

from api.billing.google_play_verifier import GooglePlayPurchase
from api.billing.apple_receipt_verifier import AppleReceipt
from api.billing.receipt_models import PurchaseStatus


class MockGooglePlayVerifier:
    """
    Mock Google Play receipt verifier for testing.
    
    Returns canned responses based on test tokens (no network calls).
    """
    
    # Test tokens (predefined for all test scenarios)
    VALID_PURCHASE = "mock_android_valid_12345"
    VALID_RENEWAL = "mock_android_renewal_67890"
    CANCELED_PURCHASE = "mock_android_canceled_11111"
    EXPIRED_PURCHASE = "mock_android_expired_22222"
    INVALID_RECEIPT = "mock_android_invalid_99999"
    NETWORK_ERROR = "mock_android_network_error"
    
    def __init__(self, package_name: str = "com.voicenotesai.test"):
        self.package_name = package_name
    
    def verify_purchase(
        self,
        product_id: str,
        purchase_token: str
    ) -> GooglePlayPurchase:
        """
        Verify Android purchase receipt (mock).
        
        Args:
            product_id: Product SKU
            purchase_token: Purchase token from Google Play
            
        Returns:
            GooglePlayPurchase with canned data
            
        Raises:
            ValueError: Invalid receipt
            ConnectionError: Network error
        """
        now = datetime.now(timezone.utc)
        
        if purchase_token == self.VALID_PURCHASE:
            return GooglePlayPurchase(
                order_id=f"GPA.1234.5678.{product_id}",
                purchase_token=purchase_token,
                product_id=product_id,
                purchase_state=0,  # 0 = Purchased
                purchase_time=now - timedelta(hours=1),
                expiry_time=now + timedelta(days=30),
                auto_renewing=True,
                acknowledged=True,
                linked_purchase_token=None  # New purchase - no renewal link
            )
        
        elif purchase_token == self.VALID_RENEWAL:
            return GooglePlayPurchase(
                order_id=f"GPA.9999.8888.{product_id}",
                purchase_token=purchase_token,
                product_id=product_id,
                purchase_state=0,  # 0 = Purchased
                purchase_time=now - timedelta(days=35),
                expiry_time=now + timedelta(days=25),
                auto_renewing=True,
                acknowledged=True,
                linked_purchase_token="previous_token_12345"  # Indicates renewal
            )
        
        elif purchase_token == self.CANCELED_PURCHASE:
            return GooglePlayPurchase(
                order_id=f"GPA.3333.4444.{product_id}",
                purchase_token=purchase_token,
                product_id=product_id,
                purchase_state=1,  # 1 = Canceled
                purchase_time=now - timedelta(days=10),
                expiry_time=now - timedelta(days=5),
                auto_renewing=False,
                acknowledged=True,
                linked_purchase_token=None  # No renewal link
            )
        
        elif purchase_token == self.EXPIRED_PURCHASE:
            return GooglePlayPurchase(
                order_id=f"GPA.5555.6666.{product_id}",
                purchase_token=purchase_token,
                product_id=product_id,
                purchase_state=0,  # 0 = Purchased (but expired)
                purchase_time=now - timedelta(days=60),
                expiry_time=now - timedelta(days=30),
                auto_renewing=False,
                acknowledged=True,
                linked_purchase_token=None  # No renewal link
            )
        
        elif purchase_token == self.INVALID_RECEIPT:
            raise ValueError("Invalid purchase token")
        
        elif purchase_token == self.NETWORK_ERROR:
            raise ConnectionError("Google Play API unreachable")
        
        else:
            raise ValueError(f"Unknown test token: {purchase_token}")


class MockAppleReceiptVerifier:
    """
    Mock Apple receipt verifier for testing.
    
    Returns canned responses based on test receipts (no network calls).
    """
    
    # Test receipts (predefined for all test scenarios)
    VALID_RECEIPT = "mock_ios_valid_base64_12345"
    VALID_RENEWAL = "mock_ios_renewal_base64_67890"
    EXPIRED_RECEIPT = "mock_ios_expired_base64_22222"
    REFUNDED_RECEIPT = "mock_ios_refunded_base64_33333"
    TRIAL_RECEIPT = "mock_ios_trial_base64_44444"
    INVALID_RECEIPT = "mock_ios_invalid_base64_99999"
    NETWORK_ERROR = "mock_ios_network_error"
    
    def __init__(self, shared_secret: str = "test_secret", sandbox: bool = True):
        self.shared_secret = shared_secret
        self.sandbox = sandbox
    
    async def verify_receipt(
        self,
        receipt_data: str
    ) -> AppleReceipt:
        """
        Verify iOS purchase receipt (mock).
        
        Args:
            receipt_data: Base64-encoded receipt from App Store
            
        Returns:
            AppleReceipt with canned data (fixed product_id for testing)
            
        Raises:
            ValueError: Invalid receipt
            ConnectionError: Network error
        """
        now = datetime.now(timezone.utc)
        # Fixed product_id for mocks (real API returns this from receipt)
        product_id = "com.voicenotesai.pro.monthly"
        
        if receipt_data == self.VALID_RECEIPT:
            return AppleReceipt(
                transaction_id="1000000123456789",
                product_id=product_id,
                purchase_date=now - timedelta(hours=2),
                expires_date=now + timedelta(days=30),
                is_trial_period=False,
                cancellation_date=None,
                auto_renew_status=True,
                original_transaction_id=None  # New purchase - no original
            )
        
        elif receipt_data == self.VALID_RENEWAL:
            return AppleReceipt(
                transaction_id="1000000987654321",
                product_id=product_id,
                purchase_date=now - timedelta(days=35),
                expires_date=now + timedelta(days=25),
                is_trial_period=False,
                cancellation_date=None,
                auto_renew_status=True,
                original_transaction_id="1000000123456789"  # Renewal - links to original
            )
        
        elif receipt_data == self.EXPIRED_RECEIPT:
            return AppleReceipt(
                transaction_id="1000000555555555",
                product_id=product_id,
                purchase_date=now - timedelta(days=60),
                expires_date=now - timedelta(days=30),
                is_trial_period=False,
                cancellation_date=None,
                auto_renew_status=False,
                original_transaction_id=None  # No renewal link
            )
        
        elif receipt_data == self.REFUNDED_RECEIPT:
            return AppleReceipt(
                transaction_id="1000000666666666",
                product_id=product_id,
                purchase_date=now - timedelta(days=10),
                expires_date=now + timedelta(days=20),
                is_trial_period=False,
                cancellation_date=now - timedelta(days=2),  # Refunded!
                auto_renew_status=False,
                original_transaction_id=None  # No renewal link
            )
        
        elif receipt_data == self.TRIAL_RECEIPT:
            return AppleReceipt(
                transaction_id="1000000777777777",
                product_id=product_id,
                purchase_date=now - timedelta(days=1),
                expires_date=now + timedelta(days=6),
                is_trial_period=True,  # Trial!
                cancellation_date=None,
                auto_renew_status=True,
                original_transaction_id=None  # Trial - no renewal link
            )
        
        elif receipt_data == self.INVALID_RECEIPT:
            raise ValueError("Invalid receipt data")
        
        elif receipt_data == self.NETWORK_ERROR:
            raise ConnectionError("Apple Receipt Validation API unreachable")
        
        else:
            raise ValueError(f"Unknown test receipt: {receipt_data}")

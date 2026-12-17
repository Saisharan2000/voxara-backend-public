"""
Apple receipt verifier (Slice 12 Rework).

Verifies iOS purchase receipts with Apple Receipt Validation API.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Optional
from enum import Enum
import logging
import httpx
import base64

logger = logging.getLogger(__name__)


class AppleEnvironment(Enum):
    """Apple receipt validation environment."""
    PRODUCTION = "production"
    SANDBOX = "sandbox"


@dataclass
class AppleReceipt:
    """Verified Apple purchase data."""
    transaction_id: str            # Unique transaction ID
    product_id: str                # Product identifier
    purchase_date: datetime        # When purchased (UTC)
    expires_date: Optional[datetime]  # Subscription expiry
    is_trial_period: bool          # Is trial?
    cancellation_date: Optional[datetime]  # If refunded
    auto_renew_status: bool        # Auto-renew enabled?
    original_transaction_id: Optional[str] = None  # For renewals - original transaction


class AppleReceiptVerifier:
    """
    Verifies iOS purchase receipts with Apple Receipt Validation API.
    
    Requires:
        - APPLE_SHARED_SECRET env var (from App Store Connect)
        - Bundle ID: com.voice

notesai.app
    """
    
    PRODUCTION_URL = "https://buy.itunes.apple.com/verifyReceipt"
    SANDBOX_URL = "https://sandbox.itunes.apple.com/verifyReceipt"
    
    def __init__(self, shared_secret: str, sandbox: bool = False):
        self.shared_secret = shared_secret
        self.environment = (
            AppleEnvironment.SANDBOX if sandbox 
            else AppleEnvironment.PRODUCTION
        )
        self.url = self.SANDBOX_URL if sandbox else self.PRODUCTION_URL
    
    async def verify_receipt(self, receipt_data: str) -> AppleReceipt:
        """
        Verify receipt with Apple API.
        
        Args:
            receipt_data: Base64-encoded receipt from iOS app
            
        Returns:
            Verified receipt data
            
        Raises:
            ValueError: If receipt is invalid
            ConnectionError: If Apple API is unreachable
        """
        payload = {
            "receipt-data": receipt_data,
            "password": self.shared_secret,
            "exclude-old-transactions": True
        }
        
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(self.url, json=payload)
                response.raise_for_status()
                data = response.json()
            
            status = data.get('status', -1)
            
            # Handle status codes
            if status == 0:
                # Valid receipt
                return self._parse_receipt(data)
            
            elif status == 21007:
                # Sandbox receipt sent to production - retry with sandbox
                if self.environment == AppleEnvironment.PRODUCTION:
                    logger.info("Retrying with sandbox environment")
                    self.url = self.SANDBOX_URL
                    return await self.verify_receipt(receipt_data)
                else:
                    raise ValueError("Receipt verification failed: already in sandbox")
            
            elif status == 21008:
                # Production receipt sent to sandbox - retry with production
                if self.environment == AppleEnvironment.SANDBOX:
                    logger.info("Retrying with production environment")
                    self.url = self.PRODUCTION_URL
                    return await self.verify_receipt(receipt_data)
                else:
                    raise ValueError("Receipt verification failed: already in production")
            
            else:
                # Other error codes
                error_messages = {
                    21000: "Malformed request",
                    21002: "Receipt data malformed",
                    21003: "Receipt authentication failed",
                    21004: "Shared secret mismatch",
                    21005: "Receipt server unavailable",
                    21006: "Receipt is valid but subscription expired",
                    21009: "Internal data access error",
                    21010: "User account not found"
                }
                error_msg = error_messages.get(status, f"Unknown error (status {status})")
                raise ValueError(f"Apple receipt verification failed: {error_msg}")
        
        except httpx.HTTPError as e:
            logger.error(f"Apple API connection error: {e}")
            raise ConnectionError(f"Apple API unreachable: {e}")
        
        except Exception as e:
            logger.error(f"Apple receipt verification error: {e}")
            raise
    
    def _parse_receipt(self, data: dict) -> AppleReceipt:
        """
        Parse Apple API response into AppleReceipt.
        
        Args:
            data: Response from Apple verifyReceipt API
            
        Returns:
            Parsed receipt data
        """
        # Get latest receipt info (most recent transaction)
        latest_receipt_info = data.get('latest_receipt_info', [])
        if not latest_receipt_info:
            raise ValueError("No receipt info found in response")
        
        # Get most recent transaction
        latest_transaction = latest_receipt_info[-1]
        
        # Parse dates
        purchase_date = self._parse_apple_date(latest_transaction.get('purchase_date_ms'))
        expires_date = self._parse_apple_date(latest_transaction.get('expires_date_ms'))
        cancellation_date = self._parse_apple_date(latest_transaction.get('cancellation_date_ms'))
        
        return AppleReceipt(
            transaction_id=latest_transaction.get('transaction_id', ''),
            product_id=latest_transaction.get('product_id', ''),
            purchase_date=purchase_date,
            expires_date=expires_date,
            is_trial_period=latest_transaction.get('is_trial_period', 'false') == 'true',
            cancellation_date=cancellation_date,
            auto_renew_status=data.get('auto_renew_status', 0) == 1,
            original_transaction_id=latest_transaction.get('original_transaction_id')  # For renewal detection
        )
    
    @staticmethod
    def _parse_apple_date(ms_timestamp: Optional[str]) -> Optional[datetime]:
        """
        Parse Apple timestamp (milliseconds since epoch) to datetime.
        
        Args:
            ms_timestamp: Timestamp in milliseconds
            
        Returns:
            Datetime object or None
        """
        if not ms_timestamp:
            return None
        
        try:
            timestamp_seconds = int(ms_timestamp) / 1000.0
            return datetime.utcfromtimestamp(timestamp_seconds)
        except (ValueError, TypeError):
            return None

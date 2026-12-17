"""
Receipt models for platform billing (Slice 12 Rework).

Unified data contracts for Google Play and Apple App Store receipts.
"""
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional


class Platform(Enum):
    """Platform where purchase occurred."""
    ANDROID = "android"
    IOS = "ios"


class PurchaseStatus(Enum):
    """Purchase status after verification."""
    ACTIVE = "active"               # Valid, active subscription
    EXPIRED = "expired"             # Subscription expired
    CANCELED = "canceled"           # User canceled
    REFUNDED = "refunded"           # Refund issued
    PENDING = "pending"             # Payment pending
    INVALID = "invalid"             # Receipt invalid


@dataclass
class VerifiedPurchase:
    """
    Unified purchase data (platform-agnostic).
    
    This is what PlatformBillingAdapter emits after verification.
    """
    transaction_id: str             # Unique transaction ID
    platform: Platform              # android or ios
    product_id: str                 # SKU (e.g., "pro_monthly")
    purchase_date: datetime         # When purchased (UTC)
    status: PurchaseStatus          # Current status
    user_id: str                    # User who made purchase
    expiry_date: Optional[datetime] = None  # Subscription expiry (if applicable)
    is_trial: bool = False          # Is trial period?
    auto_renewing: bool = True      # Auto-renew enabled?
    original_transaction_id: Optional[str] = None  # For renewals


@dataclass
class ReceiptVerificationRequest:
    """
    Request to verify a purchase receipt.
    """
    platform: Platform              # android or ios
    receipt_data: str               # Base64-encoded receipt
    product_id: str                 # Expected product ID
    user_id: str                    # User making request

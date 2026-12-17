"""
Platform Billing Adapter (Slice 12 Rework).

Orchestrates receipt verification for Android and iOS, converts to BillingFacts.
"""
from typing import List
from uuid import uuid4
from datetime import datetime, timezone

from api.billing.receipt_models import (
    ReceiptVerificationRequest,
    VerifiedPurchase,
    Platform,
    PurchaseStatus
)
from api.billing.google_play_verifier import GooglePlayVerifier
from api.billing.apple_receipt_verifier import AppleReceiptVerifier
from api.billing_boundary.models import BillingFact, BillingFactType
from api.billing_boundary.deduplicator import InMemoryEventDeduplicator
import logging

logger = logging.getLogger(__name__)


class PlatformBillingAdapter:
    """
    Platform Billing Adapter (Slice 12 Replacement).
    
    Responsibilities:
        1. Verify receipts (Android + iOS)
        2. Deduplicate transactions
        3. Normalize to BillingFacts
        4. Emit to Slice 11
    
    Does NOT:
        - Enforce entitlements
        - Mutate subscription state
        - Handle business logic
    """
    
    def __init__(
        self,
        google_verifier: GooglePlayVerifier,
        apple_verifier: AppleReceiptVerifier,
        deduplicator: InMemoryEventDeduplicator
    ):
        self.google_verifier = google_verifier
        self.apple_verifier = apple_verifier
        self.deduplicator = deduplicator
    
    async def verify_and_normalize(
        self, 
        request: ReceiptVerificationRequest
    ) -> List[BillingFact]:
        """
        Verify receipt and emit BillingFacts.
        
        Steps:
            1. Verify receipt with platform API
            2. Check for duplicate transaction
            3. Convert to BillingFact
            4. Mark transaction as processed
            5. Return facts for Slice 11
        
        Args:
            request: Receipt verification request
            
        Returns:
            List of BillingFacts (usually 1, sometimes 2 for renewals)
            
        Raises:
            ValueError: If receipt is invalid
            ConnectionError: If platform API fails
        """
        # Step 1: Verify with platform
        if request.platform == Platform.ANDROID:
            verified = await self._verify_android(request)
        elif request.platform == Platform.IOS:
            verified = await self._verify_ios(request)
        else:
            raise ValueError(f"Unsupported platform: {request.platform}")
        
        # Step 2: Deduplicate
        if self.deduplicator.is_duplicate(verified.transaction_id):
            logger.info(f"Duplicate transaction detected: {verified.transaction_id}")
            return []  # Already processed
        
        # Step 3: Convert to BillingFact
        facts = self._to_billing_facts(verified)
        
        # Step 4: Mark processed
        self.deduplicator.mark_processed(verified.transaction_id)
        
        logger.info(f"Emitted {len(facts)} billing facts for transaction {verified.transaction_id}")
        
        # Step 5: Return for Slice 11
        return facts
    
    async def _verify_android(self, request: ReceiptVerificationRequest) -> VerifiedPurchase:
        """Verify Android receipt with Google Play."""
        purchase = self.google_verifier.verify_purchase(
            product_id=request.product_id,
            purchase_token=request.receipt_data
        )
        
        return VerifiedPurchase(
            transaction_id=purchase.purchase_token,
            platform=Platform.ANDROID,
            product_id=purchase.product_id,
            purchase_date=purchase.purchase_time,
            status=self._map_google_status(purchase.purchase_state),
            user_id=request.user_id,
            expiry_date=purchase.expiry_time,
            auto_renewing=purchase.auto_renewing,
            original_transaction_id=purchase.linked_purchase_token  # Maps renewal signal
        )
    
    async def _verify_ios(self, request: ReceiptVerificationRequest) -> VerifiedPurchase:
        """Verify iOS receipt with Apple."""
        receipt = await self.apple_verifier.verify_receipt(request.receipt_data)
        
        return VerifiedPurchase(
            transaction_id=receipt.transaction_id,
            platform=Platform.IOS,
            product_id=receipt.product_id,
            purchase_date=receipt.purchase_date,
            status=self._map_apple_status(receipt),
            user_id=request.user_id,
            expiry_date=receipt.expires_date,
            is_trial=receipt.is_trial_period,
            auto_renewing=receipt.auto_renew_status,
            original_transaction_id=receipt.original_transaction_id  # Maps renewal signal
        )
    
    def _to_billing_facts(self, purchase: VerifiedPurchase) -> List[BillingFact]:
        """
        Convert VerifiedPurchase → BillingFact(s).
        
        Mapping:
            PurchaseStatus.ACTIVE (new)       → PAYMENT_SUCCEEDED + SUBSCRIPTION_CREATED
            PurchaseStatus.ACTIVE (renewal)   → PAYMENT_SUCCEEDED + SUBSCRIPTION_RENEWED
            PurchaseStatus.CANCELED           → SUBSCRIPTION_CANCELED
            PurchaseStatus.REFUNDED           → REFUND_ISSUED
            PurchaseStatus.EXPIRED            → SUBSCRIPTION_PAST_DUE (if not auto-renewing)
        """
        facts = []
        
        # Determine if new purchase or renewal
        is_renewal = purchase.original_transaction_id is not None
        
        if purchase.status == PurchaseStatus.ACTIVE:
            # Payment succeeded
            facts.append(BillingFact(
                fact_id=uuid4(),
                user_id=purchase.user_id,
                fact_type=BillingFactType.PAYMENT_SUCCEEDED,
                source="PLATFORM_BILLING",
                external_event_id=purchase.transaction_id,
                external_object_id=purchase.transaction_id,
                occurred_at=purchase.purchase_date,
                metadata={
                    "platform": purchase.platform.value,
                    "product_id": purchase.product_id,
                    "is_trial": purchase.is_trial
                }
            ))
            
            # Subscription state change
            facts.append(BillingFact(
                fact_id=uuid4(),
                user_id=purchase.user_id,
                fact_type=(
                    BillingFactType.SUBSCRIPTION_RENEWED if is_renewal
                    else BillingFactType.SUBSCRIPTION_CREATED
                ),
                source="PLATFORM_BILLING",
                external_event_id=purchase.transaction_id,
                external_object_id=purchase.transaction_id,
                occurred_at=purchase.purchase_date,
                metadata={
                    "platform": purchase.platform.value,
                    "product_id": purchase.product_id,
                    "expiry_date": purchase.expiry_date.isoformat() if purchase.expiry_date else None
                }
            ))
        
        elif purchase.status == PurchaseStatus.CANCELED:
            facts.append(BillingFact(
                fact_id=uuid4(),
                user_id=purchase.user_id,
                fact_type=BillingFactType.SUBSCRIPTION_CANCELED,
                source="PLATFORM_BILLING",
                external_event_id=purchase.transaction_id,
                external_object_id=purchase.transaction_id,
                occurred_at=purchase.purchase_date,
                metadata={"platform": purchase.platform.value}
            ))
        
        elif purchase.status == PurchaseStatus.REFUNDED:
            facts.append(BillingFact(
                fact_id=uuid4(),
                user_id=purchase.user_id,
                fact_type=BillingFactType.REFUND_ISSUED,
                source="PLATFORM_BILLING",
                external_event_id=purchase.transaction_id,
                external_object_id=purchase.transaction_id,
                occurred_at=purchase.purchase_date,
                metadata={"platform": purchase.platform.value}
            ))
        
        elif purchase.status == PurchaseStatus.EXPIRED:
            if not purchase.auto_renewing:
                facts.append(BillingFact(
                    fact_id=uuid4(),
                    user_id=purchase.user_id,
                    fact_type=BillingFactType.SUBSCRIPTION_PAST_DUE,
                    source="PLATFORM_BILLING",
                    external_event_id=purchase.transaction_id,
                    external_object_id=purchase.transaction_id,
                    occurred_at=purchase.purchase_date,
                    metadata={"platform": purchase.platform.value}
                ))
        
        return facts
    
    @staticmethod
    def _map_google_status(purchase_state: int) -> PurchaseStatus:
        """Map Google Play purchase_state to PurchaseStatus."""
        if purchase_state == 0:
            return PurchaseStatus.ACTIVE
        elif purchase_state == 1:
            return PurchaseStatus.CANCELED
        else:
            return PurchaseStatus.INVALID
    
    @staticmethod
    def _map_apple_status(receipt) -> PurchaseStatus:
        """Map Apple receipt to PurchaseStatus."""
        if receipt.cancellation_date:
            return PurchaseStatus.REFUNDED
        elif receipt.expires_date and receipt.expires_date < datetime.now(timezone.utc):
            return PurchaseStatus.EXPIRED
        else:
            return PurchaseStatus.ACTIVE

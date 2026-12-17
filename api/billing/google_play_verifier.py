"""
Google Play receipt verifier (Slice 12 Rework).

Verifies Android purchase receipts with Google Play Developer API.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Optional
import logging
import os

logger = logging.getLogger(__name__)


@dataclass
class GooglePlayPurchase:
    """Verified Google Play purchase data."""
    purchase_token: str            # Unique purchase ID
    product_id: str                # SKU (e.g., "pro_monthly")
    purchase_time: datetime        # When purchased (UTC)
    purchase_state: int            # 0=Purchased, 1=Canceled
    order_id: str                  # Google order ID
    auto_renewing: bool            # Is subscription auto-renewing?
    expiry_time: Optional[datetime]  # When subscription expires
    acknowledged: bool             # Purchase acknowledged by app
    linked_purchase_token: Optional[str] = None  # For renewals - links to original purchase


class GooglePlayVerifier:
    """
    Verifies Android purchase receipts with Google Play Developer API.
    
    Requires:
        - GOOGLE_APPLICATION_CREDENTIALS env var (service account JSON path)
        - Google Play Developer API enabled
        - Package name: com.voicenotesai.app
    """
    
    def __init__(self, package_name: str):
        self.package_name = package_name
        self.service = None  # Lazy initialization
    
    def _build_service(self):
        """
        Build Google Play Developer API service.
        
        Requires google-api-python-client and google-auth packages.
        """
        try:
            from google.oauth2 import service_account
            from googleapiclient.discovery import build
            
            credentials_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
            if not credentials_path:
                raise ValueError("GOOGLE_APPLICATION_CREDENTIALS environment variable not set")
            
            credentials = service_account.Credentials.from_service_account_file(
                credentials_path,
                scopes=["https://www.googleapis.com/auth/androidpublisher"]
            )
            
            service = build('androidpublisher', 'v3', credentials=credentials)
            logger.info("Google Play Developer API service initialized")
            return service
            
        except ImportError as e:
            logger.error(f"Missing required packages: {e}")
            raise ConnectionError(
                "Google Play API packages not installed. "
                "Install: google-auth google-api-python-client"
            )
        except Exception as e:
            logger.error(f"Failed to initialize Google Play API: {e}")
            raise ConnectionError(f"Google Play API initialization failed: {e}")
    
    def verify_purchase(
        self, 
        product_id: str, 
        purchase_token: str
    ) -> GooglePlayPurchase:
        """
        Verify purchase receipt with Google Play API.
        
        Args:
            product_id: The SKU (e.g., "pro_monthly")
            purchase_token: The purchase token from receipt
            
        Returns:
            Verified purchase data
            
        Raises:
            ValueError: If receipt is invalid or expired
            ConnectionError: If Google API is unreachable
        """
        # Lazy init service
        if self.service is None:
            self.service = self._build_service()
        
        try:
            # Call Google Play Developer API
            # Endpoint: /androidpublisher/v3/applications/{packageName}/purchases/subscriptions/{subscriptionId}/tokens/{token}
            result = self.service.purchases().subscriptions().get(
                packageName=self.package_name,
                subscriptionId=product_id,
                token=purchase_token
            ).execute()
            
            logger.info(f"Verified Google Play purchase: {purchase_token[:20]}...")
            
            # Parse response
            return GooglePlayPurchase(
                purchase_token=purchase_token,
                product_id=product_id,
                purchase_time=datetime.fromtimestamp(int(result.get('startTimeMillis', 0)) / 1000),
                purchase_state=int(result.get('paymentState', 1)),
                order_id=result.get('orderId', ''),
                auto_renewing=result.get('autoRenewing', False),
                expiry_time=datetime.fromtimestamp(int(result.get('expiryTimeMillis', 0)) / 1000) if result.get('expiryTimeMillis') else None,
                acknowledged=result.get('acknowledgementState', 0) == 1,
                linked_purchase_token=result.get('linkedPurchaseToken')  # For renewal detection
            )
            
        except Exception as e:
            logger.error(f"Google Play verification failed: {e}")
            
            # Check if it's a network/API error or invalid receipt
            error_str = str(e).lower()
            if 'not found' in error_str or 'invalid' in error_str:
                raise ValueError(f"Invalid or expired Google Play receipt: {e}")
            else:
                raise ConnectionError(f"Google Play API error: {e}")

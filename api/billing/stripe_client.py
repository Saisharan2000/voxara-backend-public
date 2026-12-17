"""
Stripe SDK client wrapper - Milestone 1.

Responsibilities:
- Wrap official Stripe SDK
- No business logic
- Simple API client operations only
"""
import os
from typing import Optional, Dict, Any
import stripe

from api.billing.models import CheckoutSession


class StripeClient:
    """Wrapper around Stripe SDK."""
    
    def __init__(self, api_key: Optional[str] = None, webhook_secret: Optional[str] = None):
        self.api_key = api_key or os.getenv("STRIPE_SECRET_KEY")
        self.webhook_secret = webhook_secret or os.getenv("STRIPE_WEBHOOK_SECRET")
        
        if not self.api_key:
            raise ValueError("STRIPE_SECRET_KEY environment variable not set")
        
        stripe.api_key = self.api_key
    
    def create_customer(self, email: str, metadata: Optional[Dict[str, Any]] = None) -> str:
        """
        Create Stripe customer.
        
        Args:
            email: Customer email
            metadata: Additional metadata (e.g., user_id)
            
        Returns:
            Stripe customer ID
        """
        customer = stripe.Customer.create(
            email=email,
            metadata=metadata or {}
        )
        return customer.id
    
    def create_checkout_session(
        self,
        customer_id: str,
        price_id: str,
        success_url: str,
        cancel_url: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> CheckoutSession:
        """
        Create Stripe checkout session.
        
        Args:
            customer_id: Stripe customer ID
            price_id: Stripe price ID
            success_url: Redirect URL on success
            cancel_url: Redirect URL on cancel
            metadata: Session metadata
            
        Returns:
            CheckoutSession with session ID and URL
        """
        session = stripe.checkout.Session.create(
            customer=customer_id,
            line_items=[{
                'price': price_id,
                'quantity': 1,
            }],
            mode='subscription',
            success_url=success_url,
            cancel_url=cancel_url,
            metadata=metadata or {},
        )
        
        return CheckoutSession(
            session_id=session.id,
            checkout_url=session.url,
            customer_id=customer_id,
        )
    
    def retrieve_subscription(self, subscription_id: str) -> Dict[str, Any]:
        """
        Retrieve Stripe subscription.
        
        Args:
            subscription_id: Stripe subscription ID
            
        Returns:
            Subscription data
        """
        return stripe.Subscription.retrieve(subscription_id)
    
    def retrieve_customer(self, customer_id: str) -> Dict[str, Any]:
        """
        Retrieve Stripe customer.
        
        Args:
            customer_id: Stripe customer ID
            
        Returns:
            Customer data
        """
        return stripe.Customer.retrieve(customer_id)
    
    def verify_webhook_signature(
        self,
        payload: bytes,
        sig_header: str,
    ) -> Dict[str, Any]:
        """
        Verify webhook signature and parse event.
        
        Args:
            payload: Raw request body
            sig_header: Stripe-Signature header value
            
        Returns:
            Parsed event data
            
        Raises:
            stripe.error.SignatureVerificationError: If signature invalid
        """
        if not self.webhook_secret:
            raise ValueError("STRIPE_WEBHOOK_SECRET not configured")
        
        event = stripe.Webhook.construct_event(
            payload,
            sig_header,
            self.webhook_secret
        )
        
        return event
    
    def cancel_subscription(
        self,
        subscription_id: str,
        at_period_end: bool = True
    ) -> Dict[str, Any]:
        """
        Cancel Stripe subscription.
        
        Args:
            subscription_id: Stripe subscription ID
            at_period_end: Cancel at period end or immediately
            
        Returns:
            Updated subscription data
        """
        if at_period_end:
            return stripe.Subscription.modify(
                subscription_id,
                cancel_at_period_end=True
            )
        else:
            return stripe.Subscription.delete(subscription_id)

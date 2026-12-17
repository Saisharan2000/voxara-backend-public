"""
Stripe repository - persistence layer for Stripe data.
"""
from typing import Optional
from uuid import UUID
from datetime import datetime

from api.billing.models import StripeCustomer, StripeSubscription


class StripeRepository:
    """
    Repository for Stripe-related data.
    
    V1: In-memory storage
    Production: PostgreSQL with RLS
    """
    
    def __init__(self):
        # In-memory storage for V1
        self._customers: dict[UUID, StripeCustomer] = {}
        self._subscriptions: dict[str, StripeSubscription] = {}
        self._processed_events: set[str] = set()
    
    # Customer operations
    
    def save_customer(self, customer: StripeCustomer):
        """Save Stripe customer mapping."""
        self._customers[customer.user_id] = customer
    
    def get_customer_by_user_id(self, user_id: UUID) -> Optional[StripeCustomer]:
        """Get customer by user ID."""
        return self._customers.get(user_id)
    
    def get_customer_by_stripe_id(self, stripe_customer_id: str) -> Optional[StripeCustomer]:
        """Get customer by Stripe customer ID."""
        for customer in self._customers.values():
            if customer.stripe_customer_id == stripe_customer_id:
                return customer
        return None
    
    # Subscription operations
    
    def save_subscription(self, subscription: StripeSubscription):
        """Save Stripe subscription."""
        self._subscriptions[subscription.stripe_subscription_id] = subscription
    
    def get_subscription_by_stripe_id(self, stripe_subscription_id: str) -> Optional[StripeSubscription]:
        """Get subscription by Stripe subscription ID."""
        return self._subscriptions.get(stripe_subscription_id)
    
    def get_subscription_by_user_id(self, user_id: UUID) -> Optional[StripeSubscription]:
        """Get subscription by user ID."""
        for subscription in self._subscriptions.values():
            if subscription.user_id == user_id:
                return subscription
        return None
    
    # Event deduplication
    
    def is_duplicate_event(self, event_id: str) -> bool:
        """
        Check if event has already been processed.
        
        Args:
            event_id: Stripe event ID
            
        Returns:
            True if duplicate, False if new
        """
        return event_id in self._processed_events
    
    def mark_event_processed(self, event_id: str, event_type: str = None, payload: dict = None):
        """
        Mark event as processed.
        
        Args:
            event_id: Stripe event ID
            event_type: Event type (optional, for future use)
            payload: Event payload (optional, for audit)
        """
        self._processed_events.add(event_id)
    
    # Testing support
    
    def clear_all(self):
        """Clear all data (for testing)."""
        self._customers.clear()
        self._subscriptions.clear()
        self._processed_events.clear()

"""
Public contracts for Slice 10 & Slice 11.

Pure protocols with no side effects.
"""
from typing import Protocol, Optional
from uuid import UUID
from .models import (
    PlanId,
    SubscriptionState,
    ResolvedEntitlements,
    UsageSnapshot,
    GraceInfo,
    AbuseFlags,
    FeatureId,
    EnforcementContext,
    EnforcementDecision,
)


class PlanResolver(Protocol):
    """Pure entitlement resolution protocol (Slice 10)."""
    
    def resolve(
        self,
        *,
        plan_id: PlanId,
        subscription_state: SubscriptionState,
        usage: Optional[UsageSnapshot] = None,
        grace: Optional[GraceInfo] = None,
        abuse: Optional[AbuseFlags] = None,
    ) -> ResolvedEntitlements:
        """
        Resolve entitlements deterministically.
        
        Same inputs → same output.
        No DB. No Stripe. No side effects.
        """
        ...


class EntitlementEnforcer(Protocol):
    """
    Runtime enforcement protocol (Slice 11).
    
    Single authoritative gatekeeper for all feature access.
    """
    
    def assert_feature_allowed(
        self,
        *,
        user_id: UUID,
        feature: FeatureId,
        context: EnforcementContext,
    ) -> EnforcementDecision:
        """
        Enforce feature access at runtime.
        
        This is the only method allowed to block/throttle/degrade behavior.
        
        Args:
            user_id: User requesting access
            feature: Feature being accessed
            context: Runtime context (surface, session, size, etc.)
            
        Returns:
            EnforcementDecision with allowed/denied/degraded/throttled mode
            
        This method:
        - Calls Slice 10 to resolve entitlements
        - Maps to runtime decision
        - Does NOT contain policy logic
        - Does NOT call Stripe
        - Does NOT write DB
        """
        ...

"""
Runtime enforcement implementation (Slice 11).

Connects Slice 10 (policy) to runtime decisions.
"""
from typing import Optional
from uuid import UUID
from datetime import datetime, timedelta, timezone
from .models import (
    FeatureId,
    EnforcementContext,
    EnforcementDecision,
    EnforcementMode,
    PlanId,
    SubscriptionState,
    ReasonCode,
    UIMessage,
    UsageSnapshot,
    GraceInfo,
    AbuseFlags,
)
from .plan_resolver import InMemoryPlanResolver
from auth.client import get_supabase_admin
from postgrest.exceptions import APIError


class RuntimeEnforcer:
    """
    Runtime enforcement implementation.
    
    This is the only component allowed to block/throttle/degrade at runtime.
    
    Responsibilities:
    - Fetch user state from DB
    - Call Slice 10 resolver
    - Map entitlements to enforcement decision
    - NO policy logic (delegates to Slice 10)
    """
    
    def __init__(self):
        self._resolver = InMemoryPlanResolver()
    
    def assert_feature_allowed(
        self,
        *,
        user_id: UUID,
        feature: FeatureId,
        context: EnforcementContext,
    ) -> EnforcementDecision:
        """
        Enforce feature access at runtime.
        
        Flow:
        1. Fetch user subscription state from DB
        2. Call Slice 10 resolver
        3. Check if feature is allowed
        4. Map to enforcement decision
        """
        # Step 1: Fetch user state from database
        user_state = self._fetch_user_state(user_id)
        
        # Step 2: Resolve entitlements using Slice 10
        entitlements = self._resolver.resolve(
            plan_id=user_state["plan_id"],
            subscription_state=user_state["subscription_state"],
            usage=user_state.get("usage"),
            grace=user_state.get("grace"),
            abuse=user_state.get("abuse"),
        )
        
        # Step 3: Map entitlements to enforcement decision for this feature
        return self._map_to_decision(feature, entitlements, context)
    
    def _fetch_user_state(self, user_id: UUID) -> dict:
        """
        Fetch user subscription state from database.
        
        Returns dict with:
        - plan_id
        - subscription_state
        - usage (optional)
        - grace (optional)
        - abuse (optional)
        """
        supabase = get_supabase_admin()
        
        # Fetch user to verify they exist and get plan_id
        # NOTE: user_id from JWT is the Supabase auth UUID, NOT users.id (internal).
        # Must query by supabase_user_id column.
        try:
            user_response = supabase.table("users").select("id, is_active, plan_id, subscription_state").eq(
                "supabase_user_id", str(user_id)
            ).single().execute()
        except APIError as e:
            # PostgREST APIError stores the code as e.code (string), NOT in e.args[0] (which is the message string).
            # The old check `isinstance(e.args[0], dict)` always evaluated to False and re-raised.
            if getattr(e, "code", None) == "PGRST116":
                user_response = None
            else:
                raise
        
        if not user_response or not user_response.data:
            # User not found in users table — check Supabase auth metadata.
            # Founders have app_metadata.role = 'founder' set via set_real_founder.sql
            # but may not have been inserted into the public users table yet.
            # Grant them POWER + ACTIVE so they can test all features.
            try:
                auth_user_response = supabase.auth.admin.get_user_by_id(str(user_id))
                role = (
                    auth_user_response.user.app_metadata.get("role", "")
                    if auth_user_response and auth_user_response.user
                    else ""
                )
            except Exception:
                role = ""

            if role == "founder":
                return {
                    "plan_id": PlanId.POWER,
                    "subscription_state": SubscriptionState.ACTIVE,
                    "usage": None,
                    "grace": None,
                    "abuse": None,
                }

            # Default non-founder unknown users to free trial
            return {
                "plan_id": PlanId.FREE,
                "subscription_state": SubscriptionState.TRIAL,
                "usage": None,
                "grace": None,
                "abuse": None,
            }
        
        user = user_response.data
        internal_id = user["id"]  # internal UUID for FK lookups

        # Check if user is active
        if not user.get("is_active", True):
            return {
                "plan_id": PlanId.FREE,
                "subscription_state": SubscriptionState.LOCKED,
                "usage": None,
                "grace": None,
                "abuse": None,
            }
        
        # Plan ID from users table (single source of truth — set by confirm-purchase / RevenueCat webhook)
        plan_name = user.get("plan_id", "free")
        plan_id = self._map_plan_type(plan_name)

        # Fetch subscription lifecycle data (status, period dates) for grace/billing
        try:
            subscription_response = supabase.table("subscriptions").select(
                "status, current_period_start, current_period_end"
            ).eq("user_id", internal_id).single().execute()

            subscription = subscription_response.data
            subscription_status = subscription.get("status", "trialing")
            cycle_start = subscription.get("current_period_start")
        except APIError as e:
            if getattr(e, "code", None) == "PGRST116":
                subscription = None
                # Fall back to users.subscription_state when no subscriptions row exists
                # (e.g. manually seeded reviewer accounts with plan_id set directly)
                subscription_status = user.get("subscription_state") or "trialing"
                cycle_start = None
            else:
                raise
        except Exception:
            subscription = None
            subscription_status = user.get("subscription_state") or "trialing"
            cycle_start = None
        
        # Map subscription status to SubscriptionState (pass full subscription data for grace computation)
        subscription_state = self._map_subscription_state(subscription_status, subscription)
        
        # Fetch usage snapshot from database
        # Use cycle_start from subscription, or default to 30 days ago
        if cycle_start:
            from dateutil.parser import parse
            cycle_start_dt = parse(cycle_start) if isinstance(cycle_start, str) else cycle_start
        else:
            cycle_start_dt = datetime.now(timezone.utc) - timedelta(days=30)
        
        # Query credits used this billing cycle
        credit_txns_response = supabase.table('credit_transactions').select('amount').eq(
            'user_id', internal_id
        ).eq('transaction_type', 'deduction').gte('created_at', cycle_start_dt.isoformat()).execute()
        
        credits_used_this_cycle = sum(abs(txn['amount']) for txn in credit_txns_response.data)
        
        # Count sessions created this billing cycle
        sessions_response = supabase.table('sessions').select('id', count='exact').eq(
            'user_id', internal_id
        ).gte('started_at', cycle_start_dt.isoformat()).execute()
        
        sessions_created = sessions_response.count or 0
        
        usage = UsageSnapshot(
            credits_used_this_cycle=credits_used_this_cycle,
            documents_uploaded=0,  # No documents table yet - feature not implemented
            sessions_created=sessions_created,
        )
        
        # Optional: Fetch grace info (if in grace state)
        grace = None
        if subscription_state == SubscriptionState.GRACE:
            # TODO: Fetch from subscriptions table
            grace = None  # GraceInfo(...)
        
        # Fetch abuse flags - detect from usage patterns
        # Simple heuristic: many sessions but low credits per session suggests abuse
        avg_credits_per_session = credits_used_this_cycle / sessions_created if sessions_created > 0 else 0
        suspected_grace_abuse = sessions_created > 10 and avg_credits_per_session < 5
        
        abuse = AbuseFlags(
            suspected_grace_abuse=suspected_grace_abuse,
            suspected_refill_abuse=False,
            automation_detected=False,
            payment_fraud=False,
        )
        
        return {
            "plan_id": plan_id,
            "subscription_state": subscription_state,
            "usage": usage,
            "grace": grace,
            "abuse": abuse,
        }
    
    def _map_plan_type(self, plan_type: str) -> PlanId:
        """Map database plan_type to PlanId enum."""
        mapping = {
            "free": PlanId.FREE,
            "student_pro": PlanId.STUDENT,
            "professional_pro": PlanId.PROFESSIONAL,
            "power": PlanId.POWER,
            "power_unlimited": PlanId.POWER_UNLIMITED,
        }
        return mapping.get(plan_type, PlanId.FREE)
    
    def _map_subscription_state(self, state: str, subscription_data: dict = None) -> SubscriptionState:
        """Map database subscription_state (Stripe status) to SubscriptionState enum.
        
        For past_due status, computes grace period from current_period_end:
        - Days 0-7: GRACE (user retains access)
        - Days 8+: PAST_DUE (user loses access)
        """
        # Handle past_due with grace period computation
        if state == "past_due" and subscription_data:
            period_end = subscription_data.get("current_period_end")
            if period_end:
                try:
                    from dateutil.parser import parse
                    period_end_dt = parse(period_end) if isinstance(period_end, str) else period_end
                    days_past_due = (datetime.now(timezone.utc) - period_end_dt).days
                    
                    # 0-7 days: GRACE, 8+ days: PAST_DUE
                    if days_past_due <= 7:
                        return SubscriptionState.GRACE
                    else:
                        return SubscriptionState.PAST_DUE
                except Exception:
                    # If parsing fails, default to GRACE (safe failure mode)
                    return SubscriptionState.GRACE
            else:
                # No period_end data, default to GRACE (safe failure mode)
                return SubscriptionState.GRACE
        
        # Standard mapping for non-past_due states
        mapping = {
            "active": SubscriptionState.ACTIVE,
            "trialing": SubscriptionState.TRIAL,
            "trial": SubscriptionState.TRIAL,
            "grace": SubscriptionState.GRACE,
            "past_due": SubscriptionState.PAST_DUE,  # Fallback if no subscription_data
            "downgraded": SubscriptionState.DOWNGRADED,
            "locked": SubscriptionState.LOCKED,
            "canceled": SubscriptionState.CANCELED,
            "incomplete": SubscriptionState.PAST_DUE,  # Treat incomplete as past_due
        }
        return mapping.get(state, SubscriptionState.TRIAL)
    
    def _map_to_decision(
        self,
        feature: FeatureId,
        entitlements,
        context: EnforcementContext,
    ) -> EnforcementDecision:
        """
        Map ResolvedEntitlements to EnforcementDecision for specific feature.
        
        This is pure mapping - no policy logic.
        """
        # Check if feature is allowed
        feature_allowed = feature in entitlements.allowed_features
        
        # Determine mode
        if not feature_allowed:
            mode = EnforcementMode.DENIED
            allowed = False
            throttle = 0.0
        elif entitlements.throttle_multiplier < 1.0:
            mode = EnforcementMode.THROTTLED
            allowed = True
            throttle = entitlements.throttle_multiplier
        elif len(entitlements.disabled_features) > 0 and entitlements.throttle_multiplier < 1.0:
            # Some features disabled AND throttled = degraded mode
            mode = EnforcementMode.DEGRADED
            allowed = True
            throttle = entitlements.throttle_multiplier
        else:
            # Full access (might have some features disabled by plan, but at full speed)
            mode = EnforcementMode.FULL
            allowed = True
            throttle = entitlements.throttle_multiplier
        
        # Select primary reason code
        reason_code = entitlements.reason_codes[0] if entitlements.reason_codes else ReasonCode.STATE_ACTIVE
        
        # Select UI message
        ui_message_enum = entitlements.ui_messages[0] if entitlements.ui_messages else UIMessage.NORMAL
        ui_message = self._get_ui_message_text(ui_message_enum, feature, feature_allowed)
        
        # Determine retry_after
        retry_after = None
        if not allowed:
            # Different retry windows based on state
            if reason_code == ReasonCode.STATE_PAST_DUE:
                retry_after = 3600  # 1 hour
            elif reason_code == ReasonCode.STATE_GRACE:
                retry_after = None  # No automatic retry
            elif reason_code == ReasonCode.STATE_LOCKED:
                retry_after = None  # Must contact support
        
        return EnforcementDecision(
            allowed=allowed,
            mode=mode,
            feature=feature,
            throttle_factor=throttle,
            reason_code=reason_code,
            ui_message=ui_message,
            retry_after_seconds=retry_after,
        )
    
    def _get_ui_message_text(
        self,
        ui_message_enum: UIMessage,
        feature: FeatureId,
        feature_allowed: bool,
    ) -> str:
        """
        Generate user-facing message text.
        
        Maps UIMessage enum to actual message string.
        """
        if ui_message_enum == UIMessage.NORMAL:
            return "Access granted"
        
        elif ui_message_enum == UIMessage.TRIAL_LIMITED:
            if feature_allowed:
                return "Limited access during trial - upgrade for full features"
            else:
                return f"{self._feature_name(feature)} requires a paid plan"
        
        elif ui_message_enum == UIMessage.PAYMENT_ISSUE:
            if feature_allowed:
                return "Limited access due to payment issue - please update payment method"
            else:
                return f"{self._feature_name(feature)} disabled due to payment issue"
        
        elif ui_message_enum == UIMessage.SUBSCRIPTION_REQUIRED:
            return f"{self._feature_name(feature)} requires an active subscription"
        
        elif ui_message_enum == UIMessage.ACCOUNT_RESTRICTED:
            return "Account restricted - please contact support"
        
        else:
            return "Access denied"
    
    def _feature_name(self, feature: FeatureId) -> str:
        """Get human-readable feature name."""
        names = {
            FeatureId.VOICE_TRANSCRIPTION: "Voice transcription",
            FeatureId.VOICE_EDITING: "Voice editing",
            FeatureId.DOCUMENT_QA: "Document Q&A",
            FeatureId.DOCUMENT_UPLOAD: "Document upload",
            FeatureId.REALTIME_STREAMING: "Real-time streaming",
            FeatureId.API_ACCESS: "API access",
            FeatureId.SESSION_HISTORY: "Session history",
            FeatureId.EXPORT: "Export",
        }
        return names.get(feature, feature.value)

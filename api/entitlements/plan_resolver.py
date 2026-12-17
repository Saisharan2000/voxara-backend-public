"""
Plan resolution logic for Slice 10.

Deterministic, stateless entitlement resolver.
"""
from typing import Optional, Set
from .models import (
    Plan,
    PlanId,
    PlanFeatures,
    SubscriptionState,
    FeatureId,
    ReasonCode,
    UIMessage,
    ResolvedEntitlements,
    UsageSnapshot,
    GraceInfo,
    AbuseFlags,
)


# Frozen plan definitions
PLANS = {
    PlanId.FREE: Plan(
        plan_id=PlanId.FREE,
        name="Free",
        features=PlanFeatures(
            features={FeatureId.VOICE_TRANSCRIPTION, FeatureId.SESSION_HISTORY},
            monthly_credits=240,
            max_documents=2,
            max_sessions=5,
            api_access=False,
            max_nodes=10000,        # Free-for-all: effectively unlimited (was 25 under old Track-8
                                    # tiering). High ceiling so no real user ever reaches it; guards
                                    # only pathological/abuse runaway growth. Notes are unlimited;
                                    # this only caps Lexi's extracted knowledge nodes.
            audio_storage_gb=0.2,   # Track 8 Addendum: 200 MB storage (NOTE: not enforced on the
                                    # capture path — leftover config; audit with the free-for-all pass)
        ),
        price_usd=0.0,
    ),
    PlanId.STUDENT: Plan(
        plan_id=PlanId.STUDENT,
        name="Starter",
        features=PlanFeatures(
            features={
                FeatureId.VOICE_TRANSCRIPTION,
                FeatureId.VOICE_EDITING,
                FeatureId.DOCUMENT_QA,
                FeatureId.DOCUMENT_UPLOAD,
                FeatureId.REALTIME_STREAMING,
                FeatureId.SESSION_HISTORY,
                FeatureId.EXPORT,
            },
            monthly_credits=2745,  # Track 22 V2: 12 credits/min × 229 min/mo at $6.99 IAP
            max_documents=5,
            max_sessions=20,
            api_access=False,
            max_nodes=100,           # Track 43: tightened from 500
            audio_storage_gb=2.0,    # Track 43: tightened from 5 GB
        ),
        price_usd=6.99,
    ),
    PlanId.PROFESSIONAL: Plan(
        plan_id=PlanId.PROFESSIONAL,
        name="Professional Pro",
        features=PlanFeatures(
            features={
                FeatureId.VOICE_TRANSCRIPTION,
                FeatureId.VOICE_EDITING,
                FeatureId.DOCUMENT_QA,
                FeatureId.DOCUMENT_UPLOAD,
                FeatureId.REALTIME_STREAMING,
                FeatureId.SESSION_HISTORY,
                FeatureId.EXPORT,
            },
            monthly_credits=5796,  # Track 22 V2: 12 credits/min × 483 min/mo at $9.99 IAP
            max_documents=12,
            max_sessions=50,
            api_access=False,
            max_nodes=2500,
            audio_storage_gb=25.0,
        ),
        price_usd=9.99,
    ),
    PlanId.POWER: Plan(
        plan_id=PlanId.POWER,
        name="Power",
        features=PlanFeatures(
            features={
                FeatureId.VOICE_TRANSCRIPTION,
                FeatureId.VOICE_EDITING,
                FeatureId.DOCUMENT_QA,
                FeatureId.DOCUMENT_UPLOAD,
                FeatureId.REALTIME_STREAMING,
                FeatureId.API_ACCESS,
                FeatureId.SESSION_HISTORY,
                FeatureId.EXPORT,
            },
            monthly_credits=23232,  # Track 22 V2: 12 credits/min × 1936 min/mo at $29.99 IAP
            max_documents=25,
            max_sessions=100,
            api_access=True,
            max_nodes=None,          # Unlimited nodes
            audio_storage_gb=100.0,
        ),
        price_usd=29.99,
    ),
    PlanId.POWER_UNLIMITED: Plan(
        plan_id=PlanId.POWER_UNLIMITED,
        name="Power Unlimited",
        features=PlanFeatures(
            features={
                FeatureId.VOICE_TRANSCRIPTION,
                FeatureId.VOICE_EDITING,
                FeatureId.DOCUMENT_QA,
                FeatureId.DOCUMENT_UPLOAD,
                FeatureId.REALTIME_STREAMING,
                FeatureId.API_ACCESS,
                FeatureId.SESSION_HISTORY,
                FeatureId.EXPORT,
            },
            monthly_credits=23232,
            max_documents=25,
            max_sessions=100,
            api_access=True,
            max_nodes=None,          # Unlimited nodes
            audio_storage_gb=100.0,
        ),
        price_usd=49.99,
    ),
}


class InMemoryPlanResolver:
    """
    Pure, deterministic plan resolver.
    
    Implements frozen state resolution matrix.
    """
    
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
        Resolve entitlements following 10-step algorithm.
        
        Deterministic: same inputs → same output.
        """
        # Step 0 - Normalize inputs
        usage = usage or UsageSnapshot()
        grace = grace or GraceInfo(
            grace_started_at=None,  # type: ignore
            grace_ends_at=None,  # type: ignore
            grace_cycle_count=0,
        )
        abuse = abuse or AbuseFlags()
        
        # Step 1 - Hard lock check
        if (
            abuse.suspected_grace_abuse
            or abuse.suspected_refill_abuse
            or abuse.automation_detected
            or abuse.payment_fraud
            or subscription_state == SubscriptionState.LOCKED
        ):
            return self._locked_entitlements()
        
        # Step 2 - Resolve base plan
        plan = PLANS[plan_id]
        
        # Step 3 - Apply state overrides
        state_override = self._get_state_override(subscription_state)
        
        # Step 4 - Compute effective feature set
        allowed_features = plan.features.features & state_override["allowed_features"]
        all_features = set(FeatureId)
        disabled_features = all_features - allowed_features
        
        # Step 5 - Apply throttle
        throttle = state_override["throttle"]
        
        # Step 6 - Apply caps
        max_docs = min(plan.features.max_documents, state_override["max_docs"])
        max_sessions = min(plan.features.max_sessions, state_override["max_sessions"])
        
        # Step 7 - Set credit behavior
        can_refill = state_override["can_refill"]
        
        # Step 8 - Compute boolean permissions
        can_edit = FeatureId.VOICE_EDITING in allowed_features
        can_ask = FeatureId.DOCUMENT_QA in allowed_features
        can_upload = FeatureId.DOCUMENT_UPLOAD in allowed_features
        can_stream = FeatureId.REALTIME_STREAMING in allowed_features
        can_use_api = FeatureId.API_ACCESS in allowed_features
        
        # Step 9 - Collect reason codes
        reason_codes = [state_override["reason_code"]]
        if throttle < 1.0:
            reason_codes.append(ReasonCode.THROTTLE_APPLIED)
        if not can_refill:
            reason_codes.append(ReasonCode.REFILL_DISABLED)
        if disabled_features:
            reason_codes.append(ReasonCode.FEATURE_DISABLED_BY_STATE)
        
        # Step 10 - Construct output
        return ResolvedEntitlements(
            allowed_features=allowed_features,
            disabled_features=disabled_features,
            throttle_multiplier=throttle,
            can_refill_credits=can_refill,
            can_upload_documents=can_upload,
            can_edit=can_edit,
            can_ask_questions=can_ask,
            can_stream=can_stream,
            can_use_api=can_use_api,
            max_documents=max_docs,
            max_sessions=max_sessions,
            reason_codes=reason_codes,
            ui_messages=[state_override["ui_message"]],
        )
    
    def _locked_entitlements(self) -> ResolvedEntitlements:
        """Hard lock - all access denied."""
        return ResolvedEntitlements(
            allowed_features=set(),
            disabled_features=set(FeatureId),
            throttle_multiplier=0.0,
            can_refill_credits=False,
            can_upload_documents=False,
            can_edit=False,
            can_ask_questions=False,
            can_stream=False,
            can_use_api=False,
            max_documents=0,
            max_sessions=0,
            reason_codes=[ReasonCode.STATE_LOCKED],
            ui_messages=[UIMessage.ACCOUNT_RESTRICTED],
        )
    
    def _get_state_override(self, state: SubscriptionState) -> dict:
        """
        State resolution matrix.
        
        Returns override configuration for the given state.
        """
        if state == SubscriptionState.ACTIVE:
            return {
                "allowed_features": set(FeatureId),  # No restrictions
                "throttle": 1.0,
                "can_refill": True,
                "max_docs": 999,
                "max_sessions": 999,
                "reason_code": ReasonCode.STATE_ACTIVE,
                "ui_message": UIMessage.NORMAL,
            }
        
        elif state == SubscriptionState.TRIAL:
            return {
                "allowed_features": {
                    FeatureId.VOICE_TRANSCRIPTION,
                    FeatureId.SESSION_HISTORY,
                },
                "throttle": 0.25,
                "can_refill": False,
                "max_docs": 1,
                "max_sessions": 1,
                "reason_code": ReasonCode.STATE_TRIAL,
                "ui_message": UIMessage.TRIAL_LIMITED,
            }
        
        elif state == SubscriptionState.GRACE:
            return {
                "allowed_features": {
                    FeatureId.VOICE_TRANSCRIPTION,
                    FeatureId.SESSION_HISTORY,
                },
                "throttle": 0.2,
                "can_refill": False,
                "max_docs": 0,
                "max_sessions": 1,
                "reason_code": ReasonCode.STATE_GRACE,
                "ui_message": UIMessage.PAYMENT_ISSUE,
            }
        
        elif state == SubscriptionState.PAST_DUE:
            return {
                "allowed_features": set(),
                "throttle": 0.0,
                "can_refill": False,
                "max_docs": 0,
                "max_sessions": 0,
                "reason_code": ReasonCode.STATE_PAST_DUE,
                "ui_message": UIMessage.SUBSCRIPTION_REQUIRED,
            }
        
        elif state == SubscriptionState.DOWNGRADED:
            return {
                "allowed_features": {
                    FeatureId.VOICE_TRANSCRIPTION,
                    FeatureId.SESSION_HISTORY,
                },
                "throttle": 0.3,
                "can_refill": False,
                "max_docs": 2,  # Free tier
                "max_sessions": 5,
                "reason_code": ReasonCode.STATE_DOWNGRADED,
                "ui_message": UIMessage.SUBSCRIPTION_REQUIRED,
            }
        
        elif state == SubscriptionState.CANCELED:
            return {
                "allowed_features": set(),
                "throttle": 0.0,
                "can_refill": False,
                "max_docs": 0,
                "max_sessions": 0,
                "reason_code": ReasonCode.STATE_CANCELED,
                "ui_message": UIMessage.SUBSCRIPTION_REQUIRED,
            }
        
        else:
            # Fallback: locked
            return {
                "allowed_features": set(),
                "throttle": 0.0,
                "can_refill": False,
                "max_docs": 0,
                "max_sessions": 0,
                "reason_code": ReasonCode.STATE_LOCKED,
                "ui_message": UIMessage.ACCOUNT_RESTRICTED,
            }

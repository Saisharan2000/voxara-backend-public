"""
Comprehensive tests for Slice 10 - Step 1: Plan Resolver.

Tests determinism, state overrides, plan resolution, and immutability.
"""
import pytest
from api.entitlements.models import (
    PlanId,
    SubscriptionState,
    FeatureId,
    ReasonCode,
    UIMessage,
    AbuseFlags,
    UsageSnapshot,
)
from api.entitlements.plan_resolver import InMemoryPlanResolver


class TestPlanResolution:
    """Test base plan resolution."""
    
    def test_free_plan_active(self):
        resolver = InMemoryPlanResolver()
        
        result = resolver.resolve(
            plan_id=PlanId.FREE,
            subscription_state=SubscriptionState.ACTIVE,
        )
        
        assert FeatureId.VOICE_TRANSCRIPTION in result.allowed_features
        assert FeatureId.VOICE_EDITING not in result.allowed_features
        assert FeatureId.DOCUMENT_QA not in result.allowed_features
        assert FeatureId.API_ACCESS not in result.allowed_features
        assert result.max_documents == 2
        assert result.throttle_multiplier == 1.0
        assert result.can_refill_credits is True
    
    def test_student_plan_active(self):
        resolver = InMemoryPlanResolver()
        
        result = resolver.resolve(
            plan_id=PlanId.STUDENT,
            subscription_state=SubscriptionState.ACTIVE,
        )
        
        assert FeatureId.VOICE_TRANSCRIPTION in result.allowed_features
        assert FeatureId.VOICE_EDITING in result.allowed_features
        assert FeatureId.DOCUMENT_QA in result.allowed_features
        assert FeatureId.API_ACCESS not in result.allowed_features
        assert result.max_documents == 5
        assert result.can_edit is True
        assert result.can_ask_questions is True
    
    def test_professional_plan_active(self):
        resolver = InMemoryPlanResolver()
        
        result = resolver.resolve(
            plan_id=PlanId.PROFESSIONAL,
            subscription_state=SubscriptionState.ACTIVE,
        )
        
        assert FeatureId.VOICE_EDITING in result.allowed_features
        assert FeatureId.DOCUMENT_QA in result.allowed_features
        assert FeatureId.API_ACCESS not in result.allowed_features
        assert result.max_documents == 12
        assert result.can_use_api is False
    
    def test_power_plan_active(self):
        resolver = InMemoryPlanResolver()
        
        result = resolver.resolve(
            plan_id=PlanId.POWER,
            subscription_state=SubscriptionState.ACTIVE,
        )
        
        assert FeatureId.API_ACCESS in result.allowed_features
        assert result.max_documents == 25
        assert result.can_use_api is True


class TestStateOverrides:
    """Test subscription state overrides."""
    
    def test_trial_state_limits_features(self):
        resolver = InMemoryPlanResolver()
        
        # Even POWER plan gets restricted in TRIAL
        result = resolver.resolve(
            plan_id=PlanId.POWER,
            subscription_state=SubscriptionState.TRIAL,
        )
        
        assert FeatureId.VOICE_TRANSCRIPTION in result.allowed_features
        assert FeatureId.VOICE_EDITING not in result.allowed_features
        assert FeatureId.API_ACCESS not in result.allowed_features
        assert result.throttle_multiplier == 0.25
        assert result.can_refill_credits is False
        assert result.max_documents == 1
        assert UIMessage.TRIAL_LIMITED in result.ui_messages
        assert ReasonCode.STATE_TRIAL in result.reason_codes
    
    def test_grace_state_limits_features(self):
        resolver = InMemoryPlanResolver()
        
        result = resolver.resolve(
            plan_id=PlanId.PROFESSIONAL,
            subscription_state=SubscriptionState.GRACE,
        )
        
        # Grace allows limited transcription only
        assert FeatureId.VOICE_TRANSCRIPTION in result.allowed_features
        assert FeatureId.VOICE_EDITING not in result.allowed_features
        assert FeatureId.DOCUMENT_QA not in result.allowed_features
        assert FeatureId.DOCUMENT_UPLOAD not in result.allowed_features
        
        assert result.throttle_multiplier == 0.2
        assert result.can_refill_credits is False
        assert result.can_edit is False
        assert result.can_ask_questions is False
        assert result.can_upload_documents is False
        assert result.max_documents == 0
        
        assert UIMessage.PAYMENT_ISSUE in result.ui_messages
        assert ReasonCode.STATE_GRACE in result.reason_codes
        assert ReasonCode.THROTTLE_APPLIED in result.reason_codes
    
    def test_past_due_blocks_everything(self):
        resolver = InMemoryPlanResolver()
        
        result = resolver.resolve(
            plan_id=PlanId.POWER,
            subscription_state=SubscriptionState.PAST_DUE,
        )
        
        assert len(result.allowed_features) == 0
        assert result.throttle_multiplier == 0.0
        assert result.can_refill_credits is False
        assert result.max_documents == 0
        assert UIMessage.SUBSCRIPTION_REQUIRED in result.ui_messages
    
    def test_downgraded_to_free_tier(self):
        resolver = InMemoryPlanResolver()
        
        result = resolver.resolve(
            plan_id=PlanId.PROFESSIONAL,
            subscription_state=SubscriptionState.DOWNGRADED,
        )
        
        # Downgraded gets free-tier behavior
        assert FeatureId.VOICE_TRANSCRIPTION in result.allowed_features
        assert FeatureId.VOICE_EDITING not in result.allowed_features
        assert result.throttle_multiplier == 0.3
        assert result.can_refill_credits is False
        assert result.max_documents == 2
        assert ReasonCode.STATE_DOWNGRADED in result.reason_codes
    
    def test_locked_state_blocks_all(self):
        resolver = InMemoryPlanResolver()
        
        result = resolver.resolve(
            plan_id=PlanId.POWER,
            subscription_state=SubscriptionState.LOCKED,
        )
        
        assert len(result.allowed_features) == 0
        assert result.throttle_multiplier == 0.0
        assert result.can_refill_credits is False
        assert result.can_edit is False
        assert result.can_use_api is False
        assert result.max_documents == 0
        assert UIMessage.ACCOUNT_RESTRICTED in result.ui_messages
        assert ReasonCode.STATE_LOCKED in result.reason_codes
    
    def test_canceled_blocks_all(self):
        resolver = InMemoryPlanResolver()
        
        result = resolver.resolve(
            plan_id=PlanId.STUDENT,
            subscription_state=SubscriptionState.CANCELED,
        )
        
        assert len(result.allowed_features) == 0
        assert result.throttle_multiplier == 0.0
        assert UIMessage.SUBSCRIPTION_REQUIRED in result.ui_messages


class TestAbuseHandling:
    """Test abuse flag enforcement."""
    
    def test_grace_abuse_locks_account(self):
        resolver = InMemoryPlanResolver()
        
        result = resolver.resolve(
            plan_id=PlanId.PROFESSIONAL,
            subscription_state=SubscriptionState.ACTIVE,
            abuse=AbuseFlags(suspected_grace_abuse=True),
        )
        
        # Abuse overrides everything
        assert len(result.allowed_features) == 0
        assert result.throttle_multiplier == 0.0
        assert ReasonCode.STATE_LOCKED in result.reason_codes
    
    def test_payment_fraud_locks_account(self):
        resolver = InMemoryPlanResolver()
        
        result = resolver.resolve(
            plan_id=PlanId.POWER,
            subscription_state=SubscriptionState.ACTIVE,
            abuse=AbuseFlags(payment_fraud=True),
        )
        
        assert len(result.allowed_features) == 0
        assert UIMessage.ACCOUNT_RESTRICTED in result.ui_messages
    
    def test_automation_detected_locks_account(self):
        resolver = InMemoryPlanResolver()
        
        result = resolver.resolve(
            plan_id=PlanId.PROFESSIONAL,
            subscription_state=SubscriptionState.ACTIVE,
            abuse=AbuseFlags(automation_detected=True),
        )
        
        assert result.throttle_multiplier == 0.0
        assert result.can_use_api is False


class TestDeterminism:
    """Test that resolver is deterministic."""
    
    def test_same_inputs_produce_same_output(self):
        resolver = InMemoryPlanResolver()
        
        result1 = resolver.resolve(
            plan_id=PlanId.PROFESSIONAL,
            subscription_state=SubscriptionState.GRACE,
        )
        
        result2 = resolver.resolve(
            plan_id=PlanId.PROFESSIONAL,
            subscription_state=SubscriptionState.GRACE,
        )
        
        assert result1.allowed_features == result2.allowed_features
        assert result1.throttle_multiplier == result2.throttle_multiplier
        assert result1.can_refill_credits == result2.can_refill_credits
        assert result1.max_documents == result2.max_documents
        assert result1.reason_codes == result2.reason_codes


class TestImmutability:
    """Test that models are immutable."""
    
    def test_resolved_entitlements_frozen(self):
        resolver = InMemoryPlanResolver()
        
        result = resolver.resolve(
            plan_id=PlanId.FREE,
            subscription_state=SubscriptionState.ACTIVE,
        )
        
        # Should not be able to modify
        with pytest.raises(AttributeError):
            result.can_edit = True  # type: ignore
    
    def test_abuse_flags_frozen(self):
        flags = AbuseFlags(payment_fraud=True)
        
        with pytest.raises(AttributeError):
            flags.payment_fraud = False  # type: ignore


class TestReasonCodes:
    """Test reason code emission."""
    
    def test_throttled_state_emits_throttle_code(self):
        resolver = InMemoryPlanResolver()
        
        result = resolver.resolve(
            plan_id=PlanId.PROFESSIONAL,
            subscription_state=SubscriptionState.TRIAL,
        )
        
        assert ReasonCode.THROTTLE_APPLIED in result.reason_codes
        assert ReasonCode.REFILL_DISABLED in result.reason_codes
        assert ReasonCode.STATE_TRIAL in result.reason_codes
    
    def test_active_state_minimal_codes(self):
        resolver = InMemoryPlanResolver()
        
        result = resolver.resolve(
            plan_id=PlanId.FREE,
            subscription_state=SubscriptionState.ACTIVE,
        )
        
        assert ReasonCode.STATE_ACTIVE in result.reason_codes
        # No throttle or refill codes since everything is normal

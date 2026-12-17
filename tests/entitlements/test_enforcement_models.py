"""
Tests for Slice 11 enforcement models and interfaces.

Tests decision contracts, modes, and serialization.
"""
import pytest
from datetime import datetime
from api.entitlements.models import (
    EnforcementMode,
    EnforcementSurface,
    EnforcementContext,
    EnforcementDecision,
    FeatureId,
    ReasonCode,
)


class TestEnforcementMode:
    """Test enforcement mode enum."""
    
    def test_all_modes_defined(self):
        """Verify all 4 enforcement modes exist."""
        assert EnforcementMode.FULL.value == "full"
        assert EnforcementMode.DEGRADED.value == "degraded"
        assert EnforcementMode.THROTTLED.value == "throttled"
        assert EnforcementMode.DENIED.value == "denied"


class TestEnforcementSurface:
    """Test enforcement surface enum."""
    
    def test_all_surfaces_defined(self):
        """Verify all enforcement surfaces exist."""
        assert EnforcementSurface.REST.value == "rest"
        assert EnforcementSurface.WEBSOCKET.value == "websocket"
        assert EnforcementSurface.WORKER.value == "worker"
        assert EnforcementSurface.BACKGROUND.value == "background"


class TestEnforcementContext:
    """Test enforcement context dataclass."""
    
    def test_minimal_context(self):
        """Context can be created with just surface."""
        ctx = EnforcementContext(surface=EnforcementSurface.REST)
        
        assert ctx.surface == EnforcementSurface.REST
        assert ctx.session_id is None
        assert ctx.is_retry is False
    
    def test_full_context(self):
        """Context can include all optional fields."""
        now = datetime.now()
        ctx = EnforcementContext(
            surface=EnforcementSurface.WEBSOCKET,
            session_id="session123",
            request_size_bytes=1024,
            audio_duration_seconds=30.5,
            is_retry=True,
            ip_hash="abc123",
            device_fingerprint="device456",
            timestamp=now,
        )
        
        assert ctx.surface == EnforcementSurface.WEBSOCKET
        assert ctx.session_id == "session123"
        assert ctx.request_size_bytes == 1024
        assert ctx.audio_duration_seconds == 30.5
        assert ctx.is_retry is True
        assert ctx.ip_hash == "abc123"
        assert ctx.device_fingerprint == "device456"
        assert ctx.timestamp == now
    
    def test_context_immutable(self):
        """Context is frozen."""
        ctx = EnforcementContext(surface=EnforcementSurface.REST)
        
        with pytest.raises(AttributeError):
            ctx.surface = EnforcementSurface.WEBSOCKET  # type: ignore


class TestEnforcementDecision:
    """Test enforcement decision dataclass."""
    
    def test_allowed_decision(self):
        """Create allowed decision."""
        decision = EnforcementDecision(
            allowed=True,
            mode=EnforcementMode.FULL,
            feature=FeatureId.VOICE_TRANSCRIPTION,
            throttle_factor=1.0,
            reason_code=ReasonCode.STATE_ACTIVE,
            ui_message="Full access",
        )
        
        assert decision.allowed is True
        assert decision.denied is False
        assert decision.mode == EnforcementMode.FULL
        assert decision.throttle_factor == 1.0
    
    def test_denied_decision(self):
        """Create denied decision."""
        decision = EnforcementDecision(
            allowed=False,
            mode=EnforcementMode.DENIED,
            feature=FeatureId.VOICE_EDITING,
            throttle_factor=0.0,
            reason_code=ReasonCode.STATE_GRACE,
            ui_message="Editing disabled during grace period",
        )
        
        assert decision.allowed is False
        assert decision.denied is True
        assert decision.mode == EnforcementMode.DENIED
    
    def test_degraded_convenience(self):
        """Test degraded property."""
        decision = EnforcementDecision(
            allowed=True,
            mode=EnforcementMode.DEGRADED,
            feature=FeatureId.VOICE_TRANSCRIPTION,
            throttle_factor=0.5,
            reason_code=ReasonCode.STATE_TRIAL,
            ui_message="Limited access during trial",
        )
        
        assert decision.allowed is True
        assert decision.denied is False
        assert decision.degraded is True
        assert decision.throttled is False
    
    def test_throttled_convenience(self):
        """Test throttled property."""
        decision = EnforcementDecision(
            allowed=True,
            mode=EnforcementMode.THROTTLED,
            feature=FeatureId.VOICE_TRANSCRIPTION,
            throttle_factor=0.25,
            reason_code=ReasonCode.THROTTLE_APPLIED,
            ui_message="Rate limited",
        )
        
        assert decision.allowed is True
        assert decision.throttled is True
        assert decision.degraded is False
    
    def test_decision_serialization(self):
        """Test to_dict serialization."""
        decision = EnforcementDecision(
            allowed=False,
            mode=EnforcementMode.DENIED,
            feature=FeatureId.API_ACCESS,
            throttle_factor=0.0,
            reason_code=ReasonCode.FEATURE_DISABLED_BY_PLAN,
            ui_message="API access requires Power plan",
            retry_after_seconds=3600,
        )
        
        result = decision.to_dict()
        
        assert result["allowed"] is False
        assert result["mode"] == "denied"
        assert result["feature"] == "api_access"
        assert result["throttle_factor"] == 0.0
        assert result["reason_code"] == "feature_disabled_by_plan"
        assert result["ui_message"] == "API access requires Power plan"
        assert result["retry_after"] == 3600
    
    def test_decision_immutable(self):
        """Decision is frozen."""
        decision = EnforcementDecision(
            allowed=True,
            mode=EnforcementMode.FULL,
            feature=FeatureId.VOICE_TRANSCRIPTION,
            throttle_factor=1.0,
            reason_code=ReasonCode.STATE_ACTIVE,
            ui_message="OK",
        )
        
        with pytest.raises(AttributeError):
            decision.allowed = False  # type: ignore


class TestEnforcementDecisionModes:
    """Test different enforcement mode scenarios."""
    
    def test_full_mode_has_no_throttle(self):
        """FULL mode should have 1.0 throttle."""
        decision = EnforcementDecision(
            allowed=True,
            mode=EnforcementMode.FULL,
            feature=FeatureId.VOICE_TRANSCRIPTION,
            throttle_factor=1.0,
            reason_code=ReasonCode.STATE_ACTIVE,
            ui_message="Normal",
        )
        
        assert decision.mode == EnforcementMode.FULL
        assert decision.throttle_factor == 1.0
        assert not decision.degraded
        assert not decision.throttled
    
    def test_denied_mode_is_not_allowed(self):
        """DENIED mode should have allowed=False."""
        decision = EnforcementDecision(
            allowed=False,
            mode=EnforcementMode.DENIED,
            feature=FeatureId.DOCUMENT_UPLOAD,
            throttle_factor=0.0,
            reason_code=ReasonCode.STATE_PAST_DUE,
            ui_message="Subscription required",
        )
        
        assert decision.mode == EnforcementMode.DENIED
        assert decision.denied
        assert not decision.allowed
    
    def test_degraded_still_allowed(self):
        """DEGRADED mode is allowed but limited."""
        decision = EnforcementDecision(
            allowed=True,
            mode=EnforcementMode.DEGRADED,
            feature=FeatureId.VOICE_TRANSCRIPTION,
            throttle_factor=0.3,
            reason_code=ReasonCode.STATE_DOWNGRADED,
            ui_message="Limited access",
        )
        
        assert decision.mode == EnforcementMode.DEGRADED
        assert decision.allowed
        assert decision.degraded
        assert not decision.denied
    
    def test_throttled_has_reduced_factor(self):
        """THROTTLED mode has throttle_factor < 1.0."""
        decision = EnforcementDecision(
            allowed=True,
            mode=EnforcementMode.THROTTLED,
            feature=FeatureId.VOICE_TRANSCRIPTION,
            throttle_factor=0.2,
            reason_code=ReasonCode.STATE_GRACE,
            ui_message="Throttled during grace",
        )
        
        assert decision.mode == EnforcementMode.THROTTLED
        assert decision.allowed
        assert decision.throttled
        assert decision.throttle_factor < 1.0

"""
Data models for Slice 10.

Frozen, immutable contracts for monetization.
"""
from dataclasses import dataclass
from enum import Enum
from typing import Set, List, Optional
from datetime import datetime


class PlanId(Enum):
    """Canonical plan identifiers."""
    FREE = "free"
    STUDENT = "student_pro"
    PROFESSIONAL = "professional_pro"
    POWER = "power"
    POWER_UNLIMITED = "power_unlimited"


class SubscriptionState(Enum):
    """Business subscription states (not Stripe states)."""
    ACTIVE = "active"
    TRIAL = "trial"
    GRACE = "grace"
    PAST_DUE = "past_due"
    DOWNGRADED = "downgraded"
    LOCKED = "locked"
    CANCELED = "canceled"


class FeatureId(Enum):
    """Canonical product features."""
    VOICE_TRANSCRIPTION = "voice_transcription"
    VOICE_EDITING = "voice_editing"
    DOCUMENT_QA = "document_qa"
    DOCUMENT_UPLOAD = "document_upload"
    REALTIME_STREAMING = "realtime_streaming"
    API_ACCESS = "api_access"
    SESSION_HISTORY = "session_history"
    EXPORT = "export"


class ReasonCode(Enum):
    """Audit trail reason codes."""
    # State reasons
    STATE_ACTIVE = "state_active"
    STATE_TRIAL = "state_trial"
    STATE_GRACE = "state_grace"
    STATE_PAST_DUE = "state_past_due"
    STATE_DOWNGRADED = "state_downgraded"
    STATE_LOCKED = "state_locked"
    STATE_CANCELED = "state_canceled"
    
    # Feature reasons
    FEATURE_DISABLED_BY_STATE = "feature_disabled_by_state"
    FEATURE_DISABLED_BY_PLAN = "feature_disabled_by_plan"
    FEATURE_DISABLED_BY_ABUSE = "feature_disabled_by_abuse"
    
    # Action reasons
    THROTTLE_APPLIED = "throttle_applied"
    REFILL_DISABLED = "refill_disabled"
    UPLOAD_DISABLED = "upload_disabled"
    EDITING_DISABLED = "editing_disabled"
    QA_DISABLED = "qa_disabled"
    API_DISABLED = "api_disabled"


class UIMessage(Enum):
    """User-facing message states."""
    NORMAL = "normal"
    TRIAL_LIMITED = "trial_limited"
    PAYMENT_ISSUE = "payment_issue"
    SUBSCRIPTION_REQUIRED = "subscription_required"
    ACCOUNT_RESTRICTED = "account_restricted"


@dataclass(frozen=True)
class PlanFeatures:
    """What a plan allows in perfect conditions."""
    features: Set[FeatureId]
    monthly_credits: int
    max_documents: int
    max_sessions: int
    api_access: bool
    max_nodes: Optional[int] = None   # None = unlimited
    audio_storage_gb: float = 0.2     # Default free-tier storage


@dataclass(frozen=True)
class Plan:
    """Frozen plan definition."""
    plan_id: PlanId
    name: str
    features: PlanFeatures
    price_usd: float


@dataclass(frozen=True)
class UsageSnapshot:
    """Usage context (not enforced here)."""
    credits_used_this_cycle: int = 0
    documents_uploaded: int = 0
    sessions_created: int = 0


@dataclass(frozen=True)
class GraceInfo:
    """Grace period metadata."""
    grace_started_at: datetime
    grace_ends_at: datetime
    grace_cycle_count: int


@dataclass(frozen=True)
class AbuseFlags:
    """Binary abuse indicators."""
    suspected_grace_abuse: bool = False
    suspected_refill_abuse: bool = False
    automation_detected: bool = False
    payment_fraud: bool = False


@dataclass(frozen=True)
class ResolvedEntitlements:
    """Final output - single source of truth."""
    allowed_features: Set[FeatureId]
    disabled_features: Set[FeatureId]
    
    throttle_multiplier: float
    
    can_refill_credits: bool
    can_upload_documents: bool
    can_edit: bool
    can_ask_questions: bool
    can_stream: bool
    can_use_api: bool
    
    max_documents: int
    max_sessions: int
    
    reason_codes: List[ReasonCode]
    ui_messages: List[UIMessage]


# === Slice 11: Enforcement Layer Models ===


class EnforcementMode(Enum):
    """Runtime enforcement behavior modes."""
    FULL = "full"
    DEGRADED = "degraded"
    THROTTLED = "throttled"
    DENIED = "denied"


class EnforcementSurface(Enum):
    """Where enforcement is happening."""
    REST = "rest"
    WEBSOCKET = "websocket"
    WORKER = "worker"
    BACKGROUND = "background"


@dataclass(frozen=True)
class EnforcementContext:
    """
    Runtime context for enforcement decisions.
    
    Read-only snapshot of request details.
    """
    surface: EnforcementSurface
    session_id: Optional[str] = None
    request_size_bytes: Optional[int] = None
    audio_duration_seconds: Optional[float] = None
    is_retry: bool = False
    ip_hash: Optional[str] = None
    device_fingerprint: Optional[str] = None
    timestamp: Optional[datetime] = None


@dataclass(frozen=True)
class EnforcementDecision:
    """
    Structured enforcement decision output.
    
    Not a boolean - provides full context for runtime behavior.
    """
    allowed: bool
    mode: EnforcementMode
    feature: FeatureId
    throttle_factor: float
    reason_code: ReasonCode
    ui_message: str
    retry_after_seconds: Optional[int] = None
    
    @property
    def denied(self) -> bool:
        """Convenience: is this a hard denial?"""
        return not self.allowed
    
    @property
    def degraded(self) -> bool:
        """Convenience: is this degraded access?"""
        return self.allowed and self.mode == EnforcementMode.DEGRADED
    
    @property
    def throttled(self) -> bool:
        """Convenience: is this throttled?"""
        return self.allowed and self.mode == EnforcementMode.THROTTLED
    
    def to_dict(self) -> dict:
        """Serialize for API responses."""
        return {
            "allowed": self.allowed,
            "mode": self.mode.value,
            "feature": self.feature.value,
            "throttle_factor": self.throttle_factor,
            "reason_code": self.reason_code.value,
            "ui_message": self.ui_message,
            "retry_after": self.retry_after_seconds,
        }

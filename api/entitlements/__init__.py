# Slice 10: Monetization & Entitlements
# Slice 11: Runtime Enforcement
# Track 8:  Feature gates + credit limit enforcement

from .enforcer import RuntimeEnforcer
from .feature_gate import gate_feature, require_feature
from .credit_enforcer import check_plan_credit_limit, CreditLimitStatus, CreditLimitDecision
from .abuse_guard import is_suspected_abuser, classify_abuse_level, AbuseLevel
from .models import (
    EnforcementMode,
    EnforcementSurface,
    EnforcementContext,
    EnforcementDecision,
    FeatureId,
)

__all__ = [
    # Slice 11 core
    "RuntimeEnforcer",
    "EnforcementMode",
    "EnforcementSurface",
    "EnforcementContext",
    "EnforcementDecision",
    "FeatureId",
    # Track 8: feature gates
    "gate_feature",
    "require_feature",
    # Track 8: credit limit policy
    "check_plan_credit_limit",
    "CreditLimitStatus",
    "CreditLimitDecision",
    # Track 8: abuse guard
    "is_suspected_abuser",
    "classify_abuse_level",
    "AbuseLevel",
]

"""
Tests for api.entitlements.credit_enforcer (Track 8, Phase 8.2).

Tests check_plan_credit_limit() across all threshold zones and edge cases,
and validates the Track 22 V2 plan allocations.
"""

import pytest
from api.entitlements.credit_enforcer import (
    check_plan_credit_limit,
    CreditLimitStatus,
    CreditLimitDecision,
)


class TestCheckPlanCreditLimit:
    """Unit tests for the pure check_plan_credit_limit() function."""

    # ------------------------------------------------------------------
    # UNDER threshold (< 80 %)
    # ------------------------------------------------------------------

    def test_zero_usage_is_under(self):
        result = check_plan_credit_limit(credits_used=0, plan_allowance=240)
        assert result.status == CreditLimitStatus.UNDER
        assert result.within_limit is True
        assert result.warn is False
        assert result.exceeded is False

    def test_below_80_percent_is_under(self):
        # 100 / 240 ≈ 41.7 %
        result = check_plan_credit_limit(credits_used=100, plan_allowance=240)
        assert result.status == CreditLimitStatus.UNDER

    def test_exactly_79_percent_is_under(self):
        # 189 / 240 = 0.7875 → UNDER
        result = check_plan_credit_limit(credits_used=189, plan_allowance=240)
        assert result.status == CreditLimitStatus.UNDER

    def test_1_credit_used_is_under(self):
        result = check_plan_credit_limit(credits_used=1, plan_allowance=240)
        assert result.status == CreditLimitStatus.UNDER

    # ------------------------------------------------------------------
    # APPROACHING threshold (80 % – 99 %)
    # ------------------------------------------------------------------

    def test_exactly_80_percent_is_approaching(self):
        # 192 / 240 = 0.80 exactly
        result = check_plan_credit_limit(credits_used=192, plan_allowance=240)
        assert result.status == CreditLimitStatus.APPROACHING
        assert result.warn is True
        assert result.exceeded is False
        assert result.within_limit is False

    def test_90_percent_is_approaching(self):
        # 216 / 240 = 0.90
        result = check_plan_credit_limit(credits_used=216, plan_allowance=240)
        assert result.status == CreditLimitStatus.APPROACHING

    def test_99_percent_is_approaching(self):
        # 238 / 240 ≈ 0.992
        result = check_plan_credit_limit(credits_used=238, plan_allowance=240)
        assert result.status == CreditLimitStatus.APPROACHING

    def test_239_of_240_is_approaching(self):
        result = check_plan_credit_limit(credits_used=239, plan_allowance=240)
        assert result.status == CreditLimitStatus.APPROACHING

    # ------------------------------------------------------------------
    # EXCEEDED threshold (>= 100 %)
    # ------------------------------------------------------------------

    def test_exactly_100_percent_is_exceeded(self):
        result = check_plan_credit_limit(credits_used=240, plan_allowance=240)
        assert result.status == CreditLimitStatus.EXCEEDED
        assert result.exceeded is True
        assert result.warn is False
        assert result.within_limit is False

    def test_over_100_percent_is_exceeded(self):
        result = check_plan_credit_limit(credits_used=300, plan_allowance=240)
        assert result.status == CreditLimitStatus.EXCEEDED
        assert result.percent_used > 1.0

    def test_double_allowance_is_exceeded(self):
        result = check_plan_credit_limit(credits_used=480, plan_allowance=240)
        assert result.status == CreditLimitStatus.EXCEEDED
        assert abs(result.percent_used - 2.0) < 1e-9

    # ------------------------------------------------------------------
    # Edge cases — unlimited / misconfigured allowance
    # ------------------------------------------------------------------

    def test_unlimited_plan_is_always_under(self):
        """plan_allowance=0 → unlimited; any usage should return UNDER."""
        result = check_plan_credit_limit(credits_used=999_999, plan_allowance=0)
        assert result.status == CreditLimitStatus.UNDER
        assert result.percent_used == 0.0

    def test_negative_allowance_treated_as_unlimited(self):
        result = check_plan_credit_limit(credits_used=500, plan_allowance=-1)
        assert result.status == CreditLimitStatus.UNDER

    def test_percent_used_is_accurate(self):
        # 60 / 240 = 0.25 exactly
        result = check_plan_credit_limit(credits_used=60, plan_allowance=240)
        assert abs(result.percent_used - 0.25) < 1e-9

    def test_result_fields_match_inputs(self):
        result = check_plan_credit_limit(credits_used=100, plan_allowance=240)
        assert result.credits_used == 100
        assert result.plan_allowance == 240

    def test_result_is_frozen_dataclass(self):
        """CreditLimitDecision must be immutable (frozen=True)."""
        result = check_plan_credit_limit(credits_used=10, plan_allowance=240)
        with pytest.raises((AttributeError, TypeError)):
            result.credits_used = 999  # type: ignore[misc]

    # ------------------------------------------------------------------
    # Plan-specific sanity checks (Track 22 V2 allocations)
    # ------------------------------------------------------------------

    def test_free_plan_240_credits_80pct_threshold(self):
        """FREE plan: 240 credits/month → APPROACHING threshold at 192."""
        result = check_plan_credit_limit(credits_used=192, plan_allowance=240)
        assert result.status == CreditLimitStatus.APPROACHING

    def test_free_plan_240_credits_exceeded(self):
        result = check_plan_credit_limit(credits_used=240, plan_allowance=240)
        assert result.status == CreditLimitStatus.EXCEEDED

    def test_student_plan_2745_credits_exceeded(self):
        """STUDENT plan: 2745 credits/month."""
        result = check_plan_credit_limit(credits_used=2745, plan_allowance=2745)
        assert result.status == CreditLimitStatus.EXCEEDED

    def test_student_plan_2745_credits_approaching(self):
        # 80 % of 2745 = 2196
        result = check_plan_credit_limit(credits_used=2196, plan_allowance=2745)
        assert result.status == CreditLimitStatus.APPROACHING

    def test_professional_plan_5796_credits_approaching(self):
        """PROFESSIONAL plan: 5796 credits/month → 80 % at 4637 (ceil of 5796×0.8=4636.8)."""
        result = check_plan_credit_limit(credits_used=4637, plan_allowance=5796)
        assert result.status == CreditLimitStatus.APPROACHING

    def test_power_plan_23232_credits_under(self):
        """POWER plan: 23232 credits/month → 1000 credits ≈ 4.3 %."""
        result = check_plan_credit_limit(credits_used=1000, plan_allowance=23232)
        assert result.status == CreditLimitStatus.UNDER


class TestCreditLimitDecisionProperties:
    """Tests for CreditLimitDecision convenience properties."""

    def test_under_properties(self):
        result = check_plan_credit_limit(0, 240)
        assert result.within_limit is True
        assert result.warn is False
        assert result.exceeded is False

    def test_approaching_properties(self):
        result = check_plan_credit_limit(200, 240)
        assert result.within_limit is False
        assert result.warn is True
        assert result.exceeded is False

    def test_exceeded_properties(self):
        result = check_plan_credit_limit(240, 240)
        assert result.within_limit is False
        assert result.warn is False
        assert result.exceeded is True

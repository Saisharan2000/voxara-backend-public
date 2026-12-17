"""
Credit limit enforcement — plan-tier monthly budget checks (Track 8, Phase 8.2).

This module answers: "Has the user hit their plan's monthly credit allowance?"

Distinct from api.billing.credit_guard, which checks the live credit balance
stored in the database.  This is a pure policy layer with no DB access.

The result informs:
- Warning banners surfaced to the user (APPROACHING)
- Whether the plan allows automatic credit refills (can_refill_credits in
  ResolvedEntitlements)
- Throttle decisions made by InMemoryPlanResolver
"""

from dataclasses import dataclass
from enum import Enum


class CreditLimitStatus(Enum):
    """How close the user is to their plan's monthly credit budget."""
    UNDER = "under"              # < 80 % consumed — no action needed
    APPROACHING = "approaching"  # 80–99 % consumed — show warning
    EXCEEDED = "exceeded"        # ≥ 100 % consumed — refills paused / throttled


@dataclass(frozen=True)
class CreditLimitDecision:
    """Outcome of a credit-limit check."""
    status: CreditLimitStatus
    credits_used: int
    plan_allowance: int
    percent_used: float  # 0.0 – 1.0+

    @property
    def warn(self) -> bool:
        """True when the user should see a low-credit warning."""
        return self.status == CreditLimitStatus.APPROACHING

    @property
    def exceeded(self) -> bool:
        """True when the user has consumed all plan-allocated credits."""
        return self.status == CreditLimitStatus.EXCEEDED

    @property
    def within_limit(self) -> bool:
        """True when no warning or limit action is required."""
        return self.status == CreditLimitStatus.UNDER


def check_plan_credit_limit(credits_used: int, plan_allowance: int) -> CreditLimitDecision:
    """
    Check whether credits_used has reached the plan's monthly allowance.

    Pure function — no DB access, no side effects, deterministic.

    Args:
        credits_used:   Credits consumed in the current billing cycle.
        plan_allowance: Maximum monthly credits for the user's plan tier.
                        Pass 0 (or negative) for unlimited plans.

    Returns:
        CreditLimitDecision with status, raw counts, and percent_used.

    Examples::

        >>> check_plan_credit_limit(100, 240)   # FREE plan, 42 %
        CreditLimitDecision(status=UNDER, ...)

        >>> check_plan_credit_limit(200, 240)   # FREE plan, 83 %
        CreditLimitDecision(status=APPROACHING, ...)

        >>> check_plan_credit_limit(240, 240)   # FREE plan, 100 %
        CreditLimitDecision(status=EXCEEDED, ...)
    """
    if plan_allowance <= 0:
        # Unlimited plan or misconfiguration — always under limit
        return CreditLimitDecision(
            status=CreditLimitStatus.UNDER,
            credits_used=credits_used,
            plan_allowance=plan_allowance,
            percent_used=0.0,
        )

    ratio = credits_used / plan_allowance

    if ratio >= 1.0:
        status = CreditLimitStatus.EXCEEDED
    elif ratio >= 0.8:
        status = CreditLimitStatus.APPROACHING
    else:
        status = CreditLimitStatus.UNDER

    return CreditLimitDecision(
        status=status,
        credits_used=credits_used,
        plan_allowance=plan_allowance,
        percent_used=ratio,
    )

"""
Abuse prevention guard — policy helpers (Track 8, Phase 8.3).

Provides a clean, testable interface over the AbuseFlags dataclass.
Supplements the heuristic computation in RuntimeEnforcer._fetch_user_state().

This module contains NO database access and NO side effects.
"""

from .models import AbuseFlags


class AbuseLevel:
    """Categorical abuse risk levels for logging and enforcement decisions."""
    NONE = "none"
    SUSPECTED = "suspected"
    CONFIRMED = "confirmed"


def is_suspected_abuser(flags: AbuseFlags) -> bool:
    """
    Return True if any abuse indicator is set.

    Used by InMemoryPlanResolver to disable refills and throttle behaviour
    when abuse is suspected.
    """
    return (
        flags.suspected_grace_abuse
        or flags.suspected_refill_abuse
        or flags.automation_detected
        or flags.payment_fraud
    )


def classify_abuse_level(flags: AbuseFlags) -> str:
    """
    Classify the severity of detected abuse signals.

    Returns:
        AbuseLevel.NONE      — no abuse indicators
        AbuseLevel.SUSPECTED — one soft signal (grace/refill abuse patterns)
        AbuseLevel.CONFIRMED — hard signals (automation or payment fraud)
    """
    if flags.payment_fraud or flags.automation_detected:
        return AbuseLevel.CONFIRMED
    if flags.suspected_grace_abuse or flags.suspected_refill_abuse:
        return AbuseLevel.SUSPECTED
    return AbuseLevel.NONE

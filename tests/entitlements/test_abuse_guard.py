"""
Tests for api.entitlements.abuse_guard (Track 8, Phase 8.3).

Tests is_suspected_abuser() and classify_abuse_level() against all
AbuseFlags combinations.
"""

import pytest
from api.entitlements.abuse_guard import (
    is_suspected_abuser,
    classify_abuse_level,
    AbuseLevel,
)
from api.entitlements.models import AbuseFlags


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _clean() -> AbuseFlags:
    return AbuseFlags()  # all False by default


def _grace_abuse() -> AbuseFlags:
    return AbuseFlags(suspected_grace_abuse=True)


def _refill_abuse() -> AbuseFlags:
    return AbuseFlags(suspected_refill_abuse=True)


def _automation() -> AbuseFlags:
    return AbuseFlags(automation_detected=True)


def _fraud() -> AbuseFlags:
    return AbuseFlags(payment_fraud=True)


def _all_flags() -> AbuseFlags:
    return AbuseFlags(
        suspected_grace_abuse=True,
        suspected_refill_abuse=True,
        automation_detected=True,
        payment_fraud=True,
    )


# ---------------------------------------------------------------------------
# is_suspected_abuser()
# ---------------------------------------------------------------------------

class TestIsSuspectedAbuser:

    def test_clean_flags_not_abuser(self):
        assert is_suspected_abuser(_clean()) is False

    def test_grace_abuse_flag_is_abuser(self):
        assert is_suspected_abuser(_grace_abuse()) is True

    def test_refill_abuse_flag_is_abuser(self):
        assert is_suspected_abuser(_refill_abuse()) is True

    def test_automation_detected_is_abuser(self):
        assert is_suspected_abuser(_automation()) is True

    def test_payment_fraud_is_abuser(self):
        assert is_suspected_abuser(_fraud()) is True

    def test_all_flags_is_abuser(self):
        assert is_suspected_abuser(_all_flags()) is True

    def test_returns_bool(self):
        assert isinstance(is_suspected_abuser(_clean()), bool)


# ---------------------------------------------------------------------------
# classify_abuse_level()
# ---------------------------------------------------------------------------

class TestClassifyAbuseLevel:

    def test_no_flags_returns_none(self):
        assert classify_abuse_level(_clean()) == AbuseLevel.NONE

    def test_grace_abuse_returns_suspected(self):
        assert classify_abuse_level(_grace_abuse()) == AbuseLevel.SUSPECTED

    def test_refill_abuse_returns_suspected(self):
        assert classify_abuse_level(_refill_abuse()) == AbuseLevel.SUSPECTED

    def test_automation_returns_confirmed(self):
        """Automation detection is a hard signal → CONFIRMED."""
        assert classify_abuse_level(_automation()) == AbuseLevel.CONFIRMED

    def test_payment_fraud_returns_confirmed(self):
        """Payment fraud is a hard signal → CONFIRMED."""
        assert classify_abuse_level(_fraud()) == AbuseLevel.CONFIRMED

    def test_all_flags_returns_confirmed(self):
        """Hard signals (automation + fraud) dominate → CONFIRMED."""
        assert classify_abuse_level(_all_flags()) == AbuseLevel.CONFIRMED

    def test_both_soft_signals_returns_suspected(self):
        flags = AbuseFlags(suspected_grace_abuse=True, suspected_refill_abuse=True)
        assert classify_abuse_level(flags) == AbuseLevel.SUSPECTED

    def test_confirmed_overrides_suspected(self):
        """If both a soft and hard signal are set, result must be CONFIRMED."""
        flags = AbuseFlags(suspected_grace_abuse=True, automation_detected=True)
        assert classify_abuse_level(flags) == AbuseLevel.CONFIRMED

    def test_abuse_level_constants_are_strings(self):
        """AbuseLevel constants are plain strings (safe to log/serialize)."""
        assert isinstance(AbuseLevel.NONE, str)
        assert isinstance(AbuseLevel.SUSPECTED, str)
        assert isinstance(AbuseLevel.CONFIRMED, str)

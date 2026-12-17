"""
Integration tests for charge_streaming_session_credits() — Step 1.5.

Tests the CURRENT credit enforcement path introduced in Phase 16.2:
    charge_streaming_session_credits() → assert_sufficient_credits()
                                       → deduct_credits(..., "stt_streaming", ...)

These replace the deleted handle_dictation() tests skipped in BUG-BE-03.
File: tests/api/test_credit_enforcement_v2.py

Design Agent scope (AGENT_COLLABORATION.md, Feb 26 2026):
  1. charge_streaming_session_credits() deducts correct credits from user balance
  2. User with 0 credits: no deduction and no exception raised to caller
  3. event_type='stt_streaming' row is passed to deduct_credits after successful session
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch, call
from uuid import uuid4, UUID

import pytest

# ---------------------------------------------------------------------------
# Path + heavy ML dependency mocks (must happen before any local imports)
# ---------------------------------------------------------------------------
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

for _mod in [
    "sentence_transformers",
    "sentence_transformers.models",
    "sentence_transformers.util",
    "huggingface_hub",
    "huggingface_hub.utils",
    "transformers",
    "boto3",
    "botocore",
    "botocore.exceptions",
]:
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

# ---------------------------------------------------------------------------
# Local imports (after sys.path is set)
# ---------------------------------------------------------------------------
from api.billing import STT_CREDITS_PER_MINUTE, estimate_credits_stt  # noqa: E402
from api.billing.credit_guard import InsufficientCreditsError           # noqa: E402
from streaming.adapters import charge_streaming_session_credits         # noqa: E402


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def user_id():
    return uuid4()


@pytest.fixture
def session_id():
    return str(uuid4())


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mock_session_mgr(user_id: UUID):
    """Return a mock _persistent_session_manager that owns session → user_id."""
    mgr = MagicMock()
    mgr.get_session_owner.return_value = str(user_id)
    return mgr


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestChargeStreamingSessionCredits:
    """Integration tests for the charge_streaming_session_credits() path."""

    def test_sufficient_credits_deducts_full_amount(self, user_id, session_id):
        """
        60-second session: assert_sufficient_credits passes → deduct_credits called
        once with the correct amount (12 credits = 1 min × 12 credits/min).
        """
        duration = 60.0
        expected_credits = estimate_credits_stt(duration)
        assert expected_credits == STT_CREDITS_PER_MINUTE  # sanity: 1 min × 12 = 12

        with patch("streaming.adapters._persistent_session_manager", _mock_session_mgr(user_id)), \
             patch("streaming.adapters.assert_sufficient_credits") as mock_assert, \
             patch("streaming.adapters.deduct_credits") as mock_deduct:

            mock_assert.return_value = None  # credits OK

            charge_streaming_session_credits(session_id, duration)

        mock_assert.assert_called_once_with(user_id, expected_credits)
        mock_deduct.assert_called_once_with(
            user_id, expected_credits, "stt_streaming", UUID(session_id)
        )

    def test_zero_credits_no_deduction_and_no_raise(self, user_id, session_id):
        """
        User has 0 credits: InsufficientCreditsError with available=0 is caught
        internally. The function must NOT raise and must NOT call deduct_credits
        (partial deduction guard: exc.available > 0 is False).
        """
        duration = 60.0
        expected_credits = estimate_credits_stt(duration)

        exc = InsufficientCreditsError(user_id, expected_credits, available=0)

        with patch("streaming.adapters._persistent_session_manager", _mock_session_mgr(user_id)), \
             patch("streaming.adapters.assert_sufficient_credits", side_effect=exc), \
             patch("streaming.adapters.deduct_credits") as mock_deduct:

            # Must not raise — function swallows the error and logs a warning
            charge_streaming_session_credits(session_id, duration)

        mock_deduct.assert_not_called()

    def test_deduction_records_stt_streaming_event_type(self, user_id, session_id):
        """
        Verify that the usage event written to the log carries event_type='stt_streaming',
        not the old 'transcription' string used by file-based dictation.
        """
        duration = 30.0  # 0.5 min → ceil(0.5 × 12) = 6 credits

        with patch("streaming.adapters._persistent_session_manager", _mock_session_mgr(user_id)), \
             patch("streaming.adapters.assert_sufficient_credits") as mock_assert, \
             patch("streaming.adapters.deduct_credits") as mock_deduct:

            mock_assert.return_value = None

            charge_streaming_session_credits(session_id, duration)

        assert mock_deduct.called, "deduct_credits should have been called"
        positional_args = mock_deduct.call_args[0]
        event_type_arg = positional_args[2]
        assert event_type_arg == "stt_streaming", (
            f"Expected event_type='stt_streaming', got '{event_type_arg}'. "
            "Streaming sessions must use a distinct event type from file-based dictation."
        )

"""
Billing and credit enforcement module.

Includes:
- Slice 7: Credit estimation, credit guard, audio utils
- Milestone 1: Billing services, credits, state management
  (Stripe direct integration removed — Phase 12.0)
"""

# Milestone 1 exports (no heavy dependencies)
from api.billing.models import (
    StripeSubscription,
    BillingState,
    BillingFact,
    StripeEventType,
)
from api.billing.state_mapper import StateMapper
from api.billing.credits import CreditRefillService
from api.billing.service import BillingService

# Slice 7 exports (credit enforcement)
from api.billing.credit_estimator import (
    estimate_credits,  # deprecated alias — kept for backward compat
    estimate_credits_stt,
    estimate_credits_llm,
    estimate_credits_voice_assistant,
    STT_CREDITS_PER_MINUTE,
    LLM_CREDITS_PER_QUERY,
    VOICE_ASSISTANT_CREDITS_PER_UTTERANCE,
)
from api.billing.credit_guard import assert_sufficient_credits, deduct_credits, InsufficientCreditsError
from api.billing.audio_utils import get_audio_duration_seconds

__all__ = [
    # Milestone 1
    "StripeSubscription",
    "BillingState",
    "BillingFact",
    "StripeEventType",
    "StateMapper",
    "CreditRefillService",
    "BillingService",
    # Slice 7
    "estimate_credits",
    "estimate_credits_stt",
    "estimate_credits_llm",
    "estimate_credits_voice_assistant",
    "STT_CREDITS_PER_MINUTE",
    "LLM_CREDITS_PER_QUERY",
    "VOICE_ASSISTANT_CREDITS_PER_UTTERANCE",
    "assert_sufficient_credits",
    "deduct_credits",
    "InsufficientCreditsError",
    "get_audio_duration_seconds",
]

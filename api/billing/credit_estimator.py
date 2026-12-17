"""
Credit estimation utility (PURE, NO DB).

Converts service usage to credit cost.

V2 Rates (Track 22):
  STT  : 12 credits / minute  (0.2 credits/sec)
  LLM  : 2 credits / query
  Voice: 3 credits / utterance
"""

import math

# ─── Service credit rates ─────────────────────────────────────────────────────

STT_CREDITS_PER_MINUTE: int = 12
"""Speech-to-text: credits charged per minute of audio (rounded up to whole minutes)."""

LLM_CREDITS_PER_QUERY: int = 2
"""LLM query (document Q&A, knowledge agent): flat credits per request."""

VOICE_ASSISTANT_CREDITS_PER_UTTERANCE: int = 3
"""Voice assistant round-trip (STT + LLM + TTS): flat credits per utterance."""


# ─── STT ─────────────────────────────────────────────────────────────────────

def estimate_credits_stt(audio_duration_seconds: float) -> int:
    """
    Estimate credit cost for speech-to-text transcription.

    Rate: 12 credits / minute (rounded up to the nearest whole minute).
    Minimum charge: 1 credit for any non-zero audio.

    Args:
        audio_duration_seconds: Duration of audio in seconds.

    Returns:
        Estimated credits required (0 for zero/negative input).

    Examples:
        >>> estimate_credits_stt(0.0)
        0
        >>> estimate_credits_stt(5.0)
        1
        >>> estimate_credits_stt(60.0)
        12
        >>> estimate_credits_stt(61.0)
        13
        >>> estimate_credits_stt(120.0)
        24
    """
    if audio_duration_seconds <= 0:
        return 0
    minutes = audio_duration_seconds / 60.0
    return max(1, math.ceil(minutes * STT_CREDITS_PER_MINUTE))


# ─── LLM ─────────────────────────────────────────────────────────────────────

def estimate_credits_llm(num_queries: int = 1) -> int:
    """
    Estimate credit cost for LLM queries (document Q&A, knowledge agent).

    Rate: 2 credits / query (flat fee regardless of token count).

    Args:
        num_queries: Number of LLM queries (default 1).

    Returns:
        Total credits required.

    Examples:
        >>> estimate_credits_llm()
        2
        >>> estimate_credits_llm(3)
        6
    """
    return max(0, num_queries) * LLM_CREDITS_PER_QUERY


# ─── Voice assistant ──────────────────────────────────────────────────────────

def estimate_credits_voice_assistant(num_utterances: int = 1) -> int:
    """
    Estimate credit cost for voice assistant round-trips (STT + LLM + TTS).

    Rate: 3 credits / utterance (flat bundled fee).

    Args:
        num_utterances: Number of voice assistant utterances (default 1).

    Returns:
        Total credits required.

    Examples:
        >>> estimate_credits_voice_assistant()
        3
        >>> estimate_credits_voice_assistant(4)
        12
    """
    return max(0, num_utterances) * VOICE_ASSISTANT_CREDITS_PER_UTTERANCE


# ─── Deprecated alias (backward compat) ──────────────────────────────────────

def estimate_credits(audio_duration_seconds: float) -> int:
    """
    DEPRECATED — use ``estimate_credits_stt()`` instead.

    Kept for backward compatibility with ``streaming/adapters.py`` and
    ``api/billing/dictation_service.py``.  Delegates to
    ``estimate_credits_stt()`` so callers automatically use the new V2 rate
    (12 credits/min) without any code changes.
    """
    return estimate_credits_stt(audio_duration_seconds)

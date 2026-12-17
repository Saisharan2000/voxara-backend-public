"""
Adapter layer for Slice 8 (Phase 16.2).

THIN WRAPPERS ONLY. No business logic. No orchestration.

Streaming dictation was removed in Phase 16.2.
Transcription is now handled entirely by Nova3LiveEngine (live WebSocket).
This file provides:
  - handle_command()               -- route + execute edit commands
  - commit_streaming_final()       -- persist final transcript from live engine
  - charge_streaming_session_credits() -- single credit charge at session end
"""

import logging
import uuid as _uuid
from datetime import datetime
from uuid import UUID
from api.dependencies import get_router, get_editing_agent, get_orchestrator, get_persistent_session_manager
from api.errors import ApiError
from api.billing import estimate_credits_stt, assert_sufficient_credits, deduct_credits, InsufficientCreditsError
from auth.session_persistence import PersistentSessionManager
from core.session.interface import SessionClosedError
from core.transcript.models import Transcript, TranscriptSegment
from core.orchestrator.execution_result import (
    ExecutionSuccess,
    ExecutionRejected,
    ExecutionNoOp,
)

logger = logging.getLogger(__name__)

# Use the shared singleton from dependencies — same instance as the streaming
# router, so session ownership (session_id → user_id) is always populated.
_persistent_session_manager = get_persistent_session_manager()


def _render_transcript_text(transcript) -> str:
    """
    Render transcript as text (same as Slice 7 helper).
    
    Args:
        transcript: Domain transcript object.
        
    Returns:
        Concatenated text from all segments.
    """
    return " ".join(segment.text for segment in transcript.segments)


def commit_streaming_final(session_id: str, text: str) -> int:
    """
    Persist the final streaming transcript text into the session, incrementing
    the version, and return the new version number.

    Called by the websocket_handler's on_final callback (from_finalize=True)
    to commit the complete utterance text obtained from Nova3LiveEngine.

    Args:
        session_id: Session ID
        text:       Full utterance text (accumulated from speech-final segments).

    Returns:
        New transcript version number.

    Raises:
        PermissionError: If session has no owner.
    """
    user_id_str = _persistent_session_manager.get_session_owner(session_id)
    if not user_id_str:
        raise PermissionError(f"Session {session_id} has no owner")

    # Determine the next monotonically-increasing version number.
    try:
        current_state = _persistent_session_manager.get_state(session_id, user_id_str)
        next_version = (
            (current_state.transcript.version + 1)
            if current_state.transcript
            else 1
        )
    except Exception:
        next_version = 1

    now = datetime.utcnow()
    segment = TranscriptSegment(
        segment_id=str(_uuid.uuid4()),
        text=text,
        start_time=0.0,
        end_time=0.0,
    )
    transcript = Transcript(
        transcript_id=str(_uuid.uuid4()),
        segments=[segment] if text else [],
        version=next_version,
        created_at=now,
        updated_at=now,
    )

    _persistent_session_manager.update_transcript(session_id, transcript)
    logger.info("[%s] commit_streaming_final: version=%d text='%s'",
                session_id, next_version, text[:60])
    return next_version


def charge_streaming_session_credits(
    session_id: str, duration_seconds: float
) -> None:
    """
    Deduct transcription credits for a completed streaming session.

    Called once at WebSocket session close (not per-chunk).  Uses wall-clock
    duration to estimate credits, then performs a single atomic deduction.
    If the user has insufficient credits at session end, deducts whatever
    remains and logs a warning (since the transcript was already delivered).

    Args:
        session_id:       Session ID (used for the usage event related_id).
        duration_seconds: Wall-clock duration of the streaming session.
    """
    user_id_str = _persistent_session_manager.get_session_owner(session_id)
    if not user_id_str:
        logger.warning(
            "charge_streaming_session_credits: no owner for session %s", session_id
        )
        return

    user_id = UUID(user_id_str)
    credits_needed = estimate_credits_stt(duration_seconds)

    if credits_needed <= 0:
        logger.debug(
            "[%s] charge_streaming_session_credits: 0 credits needed (%.1fs)",
            session_id, duration_seconds,
        )
        return

    try:
        assert_sufficient_credits(user_id, credits_needed)
        deduct_credits(user_id, credits_needed, "stt_streaming", UUID(session_id))
        logger.info(
            "[%s] Charged %d credits for %.1fs streaming session",
            session_id, credits_needed, duration_seconds,
        )
    except InsufficientCreditsError as exc:
        # Transcript already delivered -- deduct all remaining credits as
        # partial payment and log the shortfall.
        logger.warning(
            "[%s] Insufficient credits at session end (%s) -- deducting available %d",
            session_id, exc, exc.available,
        )
        if exc.available > 0:
            try:
                deduct_credits(
                    user_id, exc.available, "stt_streaming", UUID(session_id)
                )
            except Exception as inner:
                logger.error(
                    "[%s] Partial credit deduction failed: %s", session_id, inner
                )
    except Exception as exc:
        logger.error(
            "[%s] charge_streaming_session_credits failed: %s", session_id, exc
        )


def handle_command(text: str, session_id: str) -> dict:
    """
    Handle streaming edit command (calls same logic as REST /edit).
    
    Args:
        text: Command utterance
        session_id: Session ID
        
    Returns:
        dict with status, message, transcript, version
        
    Raises:
        SessionNotFoundError: If session doesn't exist
        SessionClosedError: If session is closed
    """
    # Ownership check
    user_id_str = _persistent_session_manager.get_session_owner(session_id)
    if not user_id_str:
        raise PermissionError(f"Session {session_id} has no owner")

    # Get dependencies
    router_dep = get_router()
    editing_agent = get_editing_agent()
    orchestrator = get_orchestrator()

    # Use the PersistentSessionManager directly — WS sessions live here,
    # not in the in-memory get_session_manager().
    state = _persistent_session_manager.get_state(session_id, user_id_str)
    service = _persistent_session_manager.get_transcript_service(session_id, user_id_str)
    
    # Slice 3B: Classify utterance - SAME AS REST
    route = router_dep.classify(text, language="en")
    
    # Slice 4: Generate edit plan - SAME AS REST
    plan_or_failure = editing_agent.generate_plan(
        text,
        state.transcript,
        route
    )
    
    # Slice 5: Execute plan with policy enforcement - SAME AS REST
    result = orchestrator.execute(
        route,
        plan_or_failure,
        state.transcript,
        service
    )
    
    # Map domain result → dict (same as REST)
        # NOTE:
        # This module implements transport-level delegation shims for streaming adapters.
        # Each adapter function mirrors the orchestration logic inside the corresponding Slice 7 REST handler.
        # Slice 7 is frozen and cannot be refactored; direct calls are prevented by FastAPI coupling.
        # This duplication is a mechanical, non-authoritative shim—no new logic, no branching, no divergence.
        # These adapters are explicitly subordinate to Slice 7 semantics and exist solely to bridge transport layers.
        # This exception is approved and documented per architectural review (see SLICE8_DESIGN.md).
    if isinstance(result, ExecutionSuccess):
        # Slice 6: Update session state
        _persistent_session_manager.update_transcript(session_id, result.new_transcript)
        
        return {
            "status": "success",
            "message": result.rationale,
            "transcript": _render_transcript_text(result.new_transcript),
            "version": result.new_transcript.version
        }
    
    elif isinstance(result, ExecutionRejected):
        return {
            "status": "rejected",
            "message": result.reason,
            "transcript": None,
            "version": None
        }
    
    elif isinstance(result, ExecutionNoOp):
        return {
            "status": "noop",
            "message": result.reason,
            "transcript": None,
            "version": None
        }
    
    else:
        # Should never happen (all result types covered)
        raise RuntimeError("Unknown execution result type")

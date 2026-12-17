"""
Dictation router.

Handles audio → transcript conversion via Slice 3A (dictation pipeline).
Updates session state via Slice 6.

# CREDIT ENFORCEMENT (LOCKED)
# - Credits are checked BEFORE transcription
# - Credits are deducted ONLY AFTER successful transcription
# - Editing, Q&A, and noop operations do NOT consume credits
# - Enforcement lives ONLY in Slice 7

# FEATURE GATING (Slice 11)
# - Entitlements checked via RuntimeEnforcer
# - Plan/state/abuse enforcement before business logic
# - Consistent with WebSocket enforcement
"""

import logging
from uuid import UUID
from fastapi import APIRouter, Depends, Header, HTTPException
from api.schemas.request import DictationRequest
from api.schemas.response import TranscriptResponse
from api.dependencies import get_session_manager
from api.middleware.auth import get_current_user
from api.errors import ApiError
from api.billing.dictation_service import CreditEnforcedDictationService
from api.entitlements.feature_gate import require_feature
from api.entitlements.models import FeatureId, EnforcementDecision
from core.session.interface import SessionNotFoundError, SessionClosedError

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/dictation", response_model=TranscriptResponse)
def dictation(
    req: DictationRequest,
    x_session_id: str = Header(..., description="Session ID header"),
    current_user: dict = Depends(get_current_user),
    _gate: EnforcementDecision = Depends(require_feature(FeatureId.VOICE_TRANSCRIPTION)),
    session_manager=Depends(get_session_manager),
):
    """
    Convert audio to transcript via dictation pipeline.
    
    Enforcement flow:
    1. Check feature entitlement (Slice 11)
    2. Extract audio duration
    3. Estimate credit cost
    4. Check user has sufficient credits (PRE-CHECK)
    5. Perform transcription
    6. Deduct credits ONLY on success (POST-DEDUCTION)
    
    Args:
        req: Dictation request with base64-encoded audio.
        x_session_id: Session ID from header.
        current_user: Authenticated user from JWT.
        
    Returns:
        Updated transcript and version.
        
    Raises:
        HTTPException: 401 if not authenticated, 402 if insufficient credits,
                      403 if feature not allowed, 404 if session not found,
                      409 if session closed, 423 if account locked.
    """
    user_id = UUID(current_user["user_id"])
    # Feature gate enforced by require_feature(FeatureId.VOICE_TRANSCRIPTION) in Depends

    # Get session
    try:
        service = session_manager.get_transcript_service(x_session_id)
    except SessionNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except SessionClosedError as e:
        raise HTTPException(status_code=409, detail=str(e))
    
    # Perform transcription with credit enforcement
    try:
        transcript, _metrics = CreditEnforcedDictationService.transcribe_with_credits(
            audio_base64=req.audio_base64,
            user_id=user_id,
            transcript_service=service,
            related_id=UUID(x_session_id)
        )
    except ApiError as e:
        logger.warning(f"API error: {e.code} - {e.message}")
        raise HTTPException(
            status_code=e.status_code,
            detail=e.to_dict()
        )
    except ValueError as e:
        # Invalid audio format
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        logger.error(f"Transcription failed: {e}")
        raise HTTPException(status_code=500, detail=f"Transcription failed: {e}")
    
    # Update session state via Slice 6
    session_manager.update_transcript(x_session_id, transcript)
    
    # Reconstruct full text from segments
    full_text = " ".join(segment.text for segment in transcript.segments)
    
    return TranscriptResponse(
        transcript=full_text,
        version=transcript.version,
        session_status="active"
    )

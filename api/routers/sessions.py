"""
Session management router.

Handles session creation and lifecycle via Slice 6 (SessionManager).
NO business logic. NO state storage.
"""

from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from api.schemas.response import SessionResponse, SessionCloseResponse
from api.dependencies import get_session_manager, get_current_user_id
from core.session.interface import (
    SessionNotFoundError,
    SessionAlreadyClosedError,
)
from core.transcript.models import Transcript

router = APIRouter()


def _render_transcript(transcript: Transcript) -> str:
    """
    Render transcript as text (Slice 7 adapter helper).
    
    Domain (Slice 2) exposes raw segments by design.
    API layer formats for output.
    
    Args:
        transcript: Domain transcript object.
        
    Returns:
        Concatenated text from all segments.
    """
    return " ".join(segment.text for segment in transcript.segments)


@router.post("", response_model=SessionResponse, status_code=201)
def create_session(
    session_manager=Depends(get_session_manager),
    user_id: UUID = Depends(get_current_user_id),
):
    """
    Create a new session.
    
    Returns:
        Session ID for the new session.
    """
    state = session_manager.create_session()
    return SessionResponse(session_id=state.session_id)


@router.post("/{session_id}/close", response_model=SessionCloseResponse)
def close_session(
    session_id: str,
    session_manager=Depends(get_session_manager),
    user_id: UUID = Depends(get_current_user_id),
):
    """
    Close an existing session.
    
    Args:
        session_id: ID of session to close.
        
    Returns:
        Confirmation of closure.
        
    Raises:
        HTTPException: 404 if session not found, 409 if already closed.
    """
    try:
        session_manager.close_session(session_id)
        return SessionCloseResponse(status="closed")
    except SessionNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except SessionAlreadyClosedError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.get("/{session_id}/transcript", response_model=dict)
def read_transcript(
    session_id: str,
    session_manager=Depends(get_session_manager),
    user_id: UUID = Depends(get_current_user_id),
):
    """
    Read current transcript for a session.
    
    Args:
        session_id: ID of session to read.
        
    Returns:
        Transcript data and session status.
        
    Raises:
        HTTPException: 404 if session not found.
    """
    try:
        state = session_manager.get_state(session_id)
    except SessionNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    
    if state.transcript is None:
        return {
            "transcript": None,
            "version": None,
            "session_status": "active" if state.is_active else "closed"
        }
    
    return {
        "transcript": _render_transcript(state.transcript),
        "version": state.transcript.version,
        "session_status": "active" if state.is_active else "closed"
    }

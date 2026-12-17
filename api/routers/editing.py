"""
Editing router.

Handles voice edit commands via frozen slices 3B → 4 → 5 → 6.
NO business logic. NO policy enforcement. Just orchestration.
"""

from uuid import UUID
from fastapi import APIRouter, Depends, Header, HTTPException
from api.schemas.request import EditRequest
from api.schemas.response import EditResultResponse
from api.dependencies import (
    get_session_manager,
    get_orchestrator,
    get_router,
    get_editing_agent,
    get_current_user_id,
)
from core.session.interface import SessionNotFoundError, SessionClosedError
from core.orchestrator.execution_result import (
    ExecutionSuccess,
    ExecutionRejected,
    ExecutionNoOp,
)

router = APIRouter()


@router.post("/edit", response_model=EditResultResponse)
def edit(
    req: EditRequest,
    x_session_id: str = Header(..., description="Session ID header"),
    session_manager=Depends(get_session_manager),
    router_dep=Depends(get_router),
    editing_agent=Depends(get_editing_agent),
    orchestrator=Depends(get_orchestrator),
    user_id: UUID = Depends(get_current_user_id),
):
    """
    Execute voice edit command through frozen domain slices.
    
    Flow: Slice 3B → 4 → 5 → 6 (MUST NOT be reordered).
    
    Args:
        req: Edit request with utterance.
        x_session_id: Session ID from header.
        
    Returns:
        Edit result (success, rejected, or noop).
        
    Raises:
        HTTPException: 404 if session not found, 409 if session closed.
    """
    # Fetch session state via Slice 6
    try:
        state = session_manager.get_state(x_session_id)
        service = session_manager.get_transcript_service(x_session_id)
    except SessionNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except SessionClosedError as e:
        raise HTTPException(status_code=409, detail=str(e))
    
    # Slice 3B: Classify utterance (N5: pass has_active_transcript so EDIT intents route correctly)
    route = router_dep.classify(req.utterance, language="en", has_active_transcript=state.transcript is not None)

    # Slice 4: Generate edit plan (N4: pass route.signals — generate_plan expects list[str])
    plan_or_failure = editing_agent.generate_plan(
        req.utterance,
        state.transcript,
        route.signals
    )
    
    # Slice 5: Execute plan with policy enforcement
    result = orchestrator.execute(
        route,
        plan_or_failure,
        state.transcript,
        service
    )
    
    # Map domain result → HTTP response
    if isinstance(result, ExecutionSuccess):
        # Slice 6: Update session state
        session_manager.update_transcript(x_session_id, result.new_transcript)
        
        return EditResultResponse(
            status="success",
            message=result.rationale,
            transcript=result.new_transcript.full_text(),
            version=result.new_transcript.version
        )
    
    elif isinstance(result, ExecutionRejected):
        return EditResultResponse(
            status="rejected",
            message=result.reason
        )
    
    elif isinstance(result, ExecutionNoOp):
        return EditResultResponse(
            status="noop",
            message=result.reason
        )
    
    else:
        # Should never happen (all result types covered)
        raise HTTPException(
            status_code=500,
            detail="Unknown execution result type"
        )

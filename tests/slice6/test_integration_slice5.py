"""Integration test for Slice 5 ↔ Slice 6.

Validates that SessionManager correctly integrates with ExecutionOrchestrator.
"""

import pytest
from datetime import datetime

from core.session.manager import InMemorySessionManager
from core.orchestrator.orchestrator import RuleBasedExecutionOrchestrator
from core.orchestrator.execution_result import ExecutionSuccess, ExecutionRejected
from core.routing.interface import UtteranceRoute
from core.routing.intents import UtteranceIntent
from core.agents.editing.edit_plan import EditPlan, EditPlanFailure
from core.transcript.models import Transcript, TranscriptSegment


class TestSlice5Slice6Integration:
    """Test integration between ExecutionOrchestrator and SessionManager."""
    
    def test_successful_execution_updates_session(self):
        """Successful execution should update session transcript."""
        # Setup
        session_manager = InMemorySessionManager()
        orchestrator = RuleBasedExecutionOrchestrator()
        
        # Create session with initial transcript
        session_state = session_manager.create_session()
        transcript_service = session_manager.get_transcript_service(session_state.session_id)
        
        initial_transcript = Transcript(
            transcript_id="transcript-1",
            version=0,
            segments=[
                TranscriptSegment(segment_id="seg-1", text="Hello", start_time=0.0, end_time=1.0),
                TranscriptSegment(segment_id="seg-2", text="world", start_time=1.0, end_time=2.0),
            ],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        session_manager.update_transcript(session_state.session_id, initial_transcript)
        
        # Create route and plan for deletion
        route = UtteranceRoute(
            intent=UtteranceIntent.EDIT_COMMAND,
            confidence=0.9,
            signals={}
        )
        
        plan = EditPlan(
            operation="DELETE",
            target_segment_id="seg-2",
            text=None,
            position=None,
            rationale="Delete 'world' segment"
        )
        
        # Execute via orchestrator
        result = orchestrator.execute(
            route=route,
            plan_or_failure=plan,
            transcript=initial_transcript,
            transcript_service=transcript_service
        )
        
        # Should succeed
        assert isinstance(result, ExecutionSuccess)
        assert result.new_transcript.version == 1
        assert len(result.new_transcript.segments) == 1
        
        # Update session with result
        session_manager.update_transcript(session_state.session_id, result.new_transcript)
        
        # Session should reflect new transcript
        updated_state = session_manager.get_state(session_state.session_id)
        assert updated_state.transcript.version == 1
        assert len(updated_state.transcript.segments) == 1
        assert updated_state.transcript.segments[0].text == "Hello"
    
    def test_rejected_execution_does_not_update_session(self):
        """Rejected execution should not update session transcript."""
        # Setup
        session_manager = InMemorySessionManager()
        orchestrator = RuleBasedExecutionOrchestrator()
        
        # Create session with initial transcript
        session_state = session_manager.create_session()
        transcript_service = session_manager.get_transcript_service(session_state.session_id)
        
        initial_transcript = Transcript(
            transcript_id="transcript-2",
            version=0,
            segments=[
                TranscriptSegment(segment_id="seg-1", text="Hello", start_time=0.0, end_time=1.0),
            ],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        session_manager.update_transcript(session_state.session_id, initial_transcript)
        
        # Create route and plan failure
        route = UtteranceRoute(
            intent=UtteranceIntent.EDIT_COMMAND,
            confidence=0.9,
            signals={}
        )
        
        plan_failure = EditPlanFailure(
            reason="Ambiguous command",
            needs_user_clarification=True
        )
        
        # Execute via orchestrator
        result = orchestrator.execute(
            route=route,
            plan_or_failure=plan_failure,
            transcript=initial_transcript,
            transcript_service=transcript_service
        )
        
        # Should be rejected
        assert isinstance(result, ExecutionRejected)
        
        # Session transcript should be unchanged
        state_check = session_manager.get_state(session_state.session_id)
        assert state_check.transcript.version == 0
        assert len(state_check.transcript.segments) == 1
        assert state_check.transcript.segments[0].text == "Hello"
    
    def test_orchestrator_uses_session_service(self):
        """Orchestrator should use session-specific service."""
        # Setup
        session_manager = InMemorySessionManager()
        orchestrator = RuleBasedExecutionOrchestrator()
        
        # Create two sessions
        session_a = session_manager.create_session()
        session_b = session_manager.create_session()
        
        service_a = session_manager.get_transcript_service(session_a.session_id)
        service_b = session_manager.get_transcript_service(session_b.session_id)
        
        # Services should be different
        assert service_a is not service_b
        
        # Give both sessions transcripts
        transcript_a = Transcript(
            transcript_id="transcript-3",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-a", text="Session A", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        transcript_b = Transcript(
            transcript_id="transcript-4",
            version=0,
            segments=[TranscriptSegment(segment_id="seg-b", text="Session B", start_time=0.0, end_time=1.0)],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        
        session_manager.update_transcript(session_a.session_id, transcript_a)
        session_manager.update_transcript(session_b.session_id, transcript_b)
        
        # Execute edit on Session A
        route = UtteranceRoute(intent=UtteranceIntent.EDIT_COMMAND, confidence=0.9, signals={})
        plan = EditPlan(
            operation="REPLACE",
            target_segment_id="seg-a",
            text="Modified A",
            position=None,
            rationale="Replace text"
        )
        
        result_a = orchestrator.execute(
            route=route,
            plan_or_failure=plan,
            transcript=transcript_a,
            transcript_service=service_a
        )
        
        # Update Session A
        assert isinstance(result_a, ExecutionSuccess)
        session_manager.update_transcript(session_a.session_id, result_a.new_transcript)
        
        # Session A modified, Session B unchanged
        state_a = session_manager.get_state(session_a.session_id)
        state_b = session_manager.get_state(session_b.session_id)
        
        assert state_a.transcript.segments[0].text == "Modified A"
        assert state_b.transcript.segments[0].text == "Session B"

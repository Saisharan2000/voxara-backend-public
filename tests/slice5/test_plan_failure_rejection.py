"""
Tests for plan failure rejection.

Test bucket: EditPlanFailure should be rejected, not applied.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pytest
from datetime import datetime
from core.orchestrator.orchestrator import RuleBasedExecutionOrchestrator
from core.orchestrator.execution_result import ExecutionSuccess, ExecutionRejected, ExecutionNoOp
from core.routing.interface import UtteranceRoute
from core.routing.intents import UtteranceIntent
from core.agents.editing.edit_plan import EditPlanFailure
from core.transcript.models import Transcript, TranscriptSegment
from core.transcript.service import InMemoryTranscriptService


class TestPlanFailureRejection:
    """Plan failure rejection test suite."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.orchestrator = RuleBasedExecutionOrchestrator()
        self.transcript_service = InMemoryTranscriptService()
        
        segments = [TranscriptSegment("seg_1", "Test", 0.0, 1.0)]
        self.transcript = Transcript(
            transcript_id="test",
            segments=segments,
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        
        self.edit_route = UtteranceRoute(
            intent=UtteranceIntent.EDIT_COMMAND,
            confidence=0.85,
            signals=["edit_keyword:delete"]
        )
    
    def test_ambiguous_failure_rejected(self):
        """Test ambiguous command failure is rejected."""
        failure = EditPlanFailure(
            reason="Unable to safely infer edit operation",
            needs_user_clarification=True
        )
        
        result = self.orchestrator.execute(
            self.edit_route,
            failure,
            self.transcript,
            self.transcript_service
        )
        
        assert isinstance(result, ExecutionRejected)
        assert "Planning failed" in result.reason
        assert len(result.user_message) > 0
        assert "more specific" in result.user_message.lower() or "clarif" in result.user_message.lower()
    
    def test_missing_text_failure_rejected(self):
        """Test missing text failure is rejected."""
        failure = EditPlanFailure(
            reason="Replace command missing replacement text",
            needs_user_clarification=True
        )
        
        result = self.orchestrator.execute(
            self.edit_route,
            failure,
            self.transcript,
            self.transcript_service
        )
        
        assert isinstance(result, ExecutionRejected)
        assert "Planning failed" in result.reason
        assert "missing replacement text" in result.reason
    
    def test_empty_transcript_failure_rejected(self):
        """Test empty transcript failure is rejected."""
        failure = EditPlanFailure(
            reason="Transcript is empty, nothing to delete",
            needs_user_clarification=False
        )
        
        result = self.orchestrator.execute(
            self.edit_route,
            failure,
            self.transcript,
            self.transcript_service
        )
        
        assert isinstance(result, ExecutionRejected)
        assert "empty" in result.reason.lower()
    
    def test_failure_never_mutates_transcript(self):
        """Test plan failure never mutates transcript."""
        failure = EditPlanFailure(
            reason="Test failure",
            needs_user_clarification=True
        )
        
        original_version = self.transcript.version
        original_length = len(self.transcript.segments)
        
        result = self.orchestrator.execute(
            self.edit_route,
            failure,
            self.transcript,
            self.transcript_service
        )
        
        assert isinstance(result, ExecutionRejected)
        assert self.transcript.version == original_version
        assert len(self.transcript.segments) == original_length
    
    def test_user_message_present(self):
        """Test all rejections have user-friendly message."""
        failures = [
            EditPlanFailure("Ambiguous", True),
            EditPlanFailure("Missing text", True),
            EditPlanFailure("Empty transcript", False)
        ]
        
        for failure in failures:
            result = self.orchestrator.execute(
                self.edit_route,
                failure,
                self.transcript,
                self.transcript_service
            )
            
            assert isinstance(result, ExecutionRejected)
            assert len(result.user_message) > 0
            assert result.user_message != result.reason  # User message should be different from technical reason

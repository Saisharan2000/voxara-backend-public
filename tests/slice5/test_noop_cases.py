"""
Tests for no-op cases.

Test bucket: Cases where orchestrator correctly does nothing.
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
from core.agents.editing.edit_plan import EditPlan, EditPlanFailure
from core.transcript.models import Transcript, TranscriptSegment
from core.transcript.service import InMemoryTranscriptService


class TestNoOpCases:
    """No-op test suite."""
    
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
    
    def test_dictation_with_any_plan(self):
        """Test DICTATION intent results in no-op regardless of plan."""
        route = UtteranceRoute(
            intent=UtteranceIntent.DICTATION,
            confidence=0.8,
            signals=[]
        )
        
        plan = EditPlan("DELETE", "seg_1", None, None, "Test")
        
        result = self.orchestrator.execute(
            route, plan, self.transcript, self.transcript_service
        )
        
        assert isinstance(result, ExecutionNoOp)
    
    def test_noop_has_reason(self):
        """Test all no-ops have clear reason."""
        intents = [
            UtteranceIntent.DICTATION,
            UtteranceIntent.KNOWLEDGE_QUERY,
            UtteranceIntent.APP_COMMAND,
            UtteranceIntent.UNKNOWN
        ]
        
        plan = EditPlan("DELETE", "seg_1", None, None, "Test")
        
        for intent in intents:
            route = UtteranceRoute(intent, 0.8, [])
            result = self.orchestrator.execute(
                route, plan, self.transcript, self.transcript_service
            )
            
            assert isinstance(result, ExecutionNoOp)
            assert len(result.reason) > 0
            assert intent.value in result.reason
    
    def test_noop_with_plan_failure(self):
        """Test non-edit intent with plan failure is no-op (not rejected)."""
        route = UtteranceRoute(
            intent=UtteranceIntent.DICTATION,
            confidence=0.8,
            signals=[]
        )
        
        failure = EditPlanFailure("Test failure", True)
        
        result = self.orchestrator.execute(
            route, failure, self.transcript, self.transcript_service
        )
        
        # Should be no-op because route intent is not EDIT_COMMAND
        # (checked before plan failure check)
        assert isinstance(result, ExecutionNoOp)
    
    def test_noop_never_calls_slice2(self):
        """Test no-op never calls transcript service."""
        route = UtteranceRoute(
            intent=UtteranceIntent.DICTATION,
            confidence=0.8,
            signals=[]
        )
        
        plan = EditPlan("DELETE", "seg_1", None, None, "Test")
        
        # Track service calls by checking transcript version
        original_version = self.transcript.version
        
        result = self.orchestrator.execute(
            route, plan, self.transcript, self.transcript_service
        )
        
        assert isinstance(result, ExecutionNoOp)
        # Transcript unchanged (service never called)
        assert self.transcript.version == original_version


class TestDeterminism:
    """Determinism tests for orchestrator."""
    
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
    
    def test_same_inputs_same_output_type(self):
        """Test same inputs produce same output type."""
        route = UtteranceRoute(
            intent=UtteranceIntent.EDIT_COMMAND,
            confidence=0.9,
            signals=[]
        )
        
        plan = EditPlan("DELETE", "seg_1", None, None, "Delete")
        
        result1 = self.orchestrator.execute(
            route, plan, self.transcript, self.transcript_service
        )
        
        # Reset service state
        self.transcript_service = InMemoryTranscriptService()
        
        result2 = self.orchestrator.execute(
            route, plan, self.transcript, self.transcript_service
        )
        
        assert type(result1) == type(result2)
    
    def test_always_returns_result(self):
        """Test orchestrator always returns a result."""
        test_cases = [
            (UtteranceIntent.EDIT_COMMAND, EditPlan("DELETE", "seg_1", None, None, "Test")),
            (UtteranceIntent.DICTATION, EditPlan("DELETE", "seg_1", None, None, "Test")),
            (UtteranceIntent.EDIT_COMMAND, EditPlanFailure("Test", True)),
        ]
        
        for intent, plan_or_failure in test_cases:
            route = UtteranceRoute(intent, 0.8, [])
            result = self.orchestrator.execute(
                route, plan_or_failure, self.transcript, self.transcript_service
            )
            
            assert result is not None
            assert isinstance(result, (ExecutionSuccess, ExecutionRejected, ExecutionNoOp))

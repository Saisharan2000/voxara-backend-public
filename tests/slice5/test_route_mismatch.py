"""
Tests for route intent mismatch cases.

Test bucket: Non-edit intents should result in no-op.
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
from core.agents.editing.edit_plan import EditPlan
from core.transcript.models import Transcript, TranscriptSegment
from core.transcript.service import InMemoryTranscriptService


class TestRouteMismatch:
    """Route mismatch test suite."""
    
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
        
        # Create a valid edit plan (that should be ignored)
        self.plan = EditPlan(
            operation="DELETE",
            target_segment_id="seg_1",
            position=None,
            text=None,
            rationale="Delete"
        )
    
    def test_dictation_intent_noop(self):
        """Test DICTATION intent results in no-op."""
        route = UtteranceRoute(
            intent=UtteranceIntent.DICTATION,
            confidence=0.8,
            signals=["default_dictation"]
        )
        
        result = self.orchestrator.execute(
            route,
            self.plan,
            self.transcript,
            self.transcript_service
        )
        
        assert isinstance(result, ExecutionNoOp)
        assert "DICTATION" in result.reason
        assert "not EDIT_COMMAND" in result.reason
    
    def test_knowledge_query_intent_noop(self):
        """Test KNOWLEDGE_QUERY intent results in no-op."""
        route = UtteranceRoute(
            intent=UtteranceIntent.KNOWLEDGE_QUERY,
            confidence=0.85,
            signals=["question_starter:what"]
        )
        
        result = self.orchestrator.execute(
            route,
            self.plan,
            self.transcript,
            self.transcript_service
        )
        
        assert isinstance(result, ExecutionNoOp)
        assert "KNOWLEDGE_QUERY" in result.reason
    
    def test_app_command_intent_noop(self):
        """Test APP_COMMAND intent results in no-op."""
        route = UtteranceRoute(
            intent=UtteranceIntent.APP_COMMAND,
            confidence=0.9,
            signals=["app_keyword:undo"]
        )
        
        result = self.orchestrator.execute(
            route,
            self.plan,
            self.transcript,
            self.transcript_service
        )
        
        assert isinstance(result, ExecutionNoOp)
        assert "APP_COMMAND" in result.reason
    
    def test_unknown_intent_noop(self):
        """Test UNKNOWN intent results in no-op."""
        route = UtteranceRoute(
            intent=UtteranceIntent.UNKNOWN,
            confidence=0.4,
            signals=["too_short"]
        )
        
        result = self.orchestrator.execute(
            route,
            self.plan,
            self.transcript,
            self.transcript_service
        )
        
        assert isinstance(result, ExecutionNoOp)
        assert "UNKNOWN" in result.reason
    
    def test_noop_never_mutates_transcript(self):
        """Test no-op never mutates transcript."""
        route = UtteranceRoute(
            intent=UtteranceIntent.DICTATION,
            confidence=0.8,
            signals=[]
        )
        
        original_version = self.transcript.version
        original_length = len(self.transcript.segments)
        
        result = self.orchestrator.execute(
            route,
            self.plan,
            self.transcript,
            self.transcript_service
        )
        
        assert isinstance(result, ExecutionNoOp)
        assert self.transcript.version == original_version
        assert len(self.transcript.segments) == original_length

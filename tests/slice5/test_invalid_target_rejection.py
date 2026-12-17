"""
Tests for invalid target rejection.

Test bucket: Plans with invalid targets should be rejected.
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


class TestInvalidTargetRejection:
    """Invalid target rejection test suite."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.orchestrator = RuleBasedExecutionOrchestrator()
        self.transcript_service = InMemoryTranscriptService()
        
        segments = [
            TranscriptSegment("seg_1", "First", 0.0, 1.0),
            TranscriptSegment("seg_2", "Second", 1.0, 2.0)
        ]
        
        self.transcript = Transcript(
            transcript_id="test",
            segments=segments,
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        
        self.edit_route = UtteranceRoute(
            intent=UtteranceIntent.EDIT_COMMAND,
            confidence=0.9,
            signals=["edit_keyword:delete"]
        )
    
    def test_nonexistent_target_rejected(self):
        """Test plan with nonexistent target is rejected."""
        plan = EditPlan(
            operation="DELETE",
            target_segment_id="seg_999",  # Doesn't exist
            position=None,
            text=None,
            rationale="Delete nonexistent"
        )
        
        result = self.orchestrator.execute(
            self.edit_route,
            plan,
            self.transcript,
            self.transcript_service
        )
        
        assert isinstance(result, ExecutionRejected)
        assert "does not exist" in result.reason.lower()
        assert len(result.user_message) > 0
    
    def test_empty_transcript_rejected(self):
        """Test plan on empty transcript is rejected."""
        empty_transcript = Transcript(
            transcript_id="empty",
            segments=[],
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        
        plan = EditPlan(
            operation="DELETE",
            target_segment_id="seg_1",
            position=None,
            text=None,
            rationale="Delete"
        )
        
        result = self.orchestrator.execute(
            self.edit_route,
            plan,
            empty_transcript,
            self.transcript_service
        )
        
        assert isinstance(result, ExecutionRejected)
        assert "empty" in result.reason.lower()
    
    def test_invalid_position_rejected(self):
        """Test INSERT with invalid position is rejected."""
        plan = EditPlan(
            operation="INSERT",
            target_segment_id="seg_1",
            position="INVALID",  # Not BEFORE or AFTER
            text="Text",
            rationale="Insert"
        )
        
        result = self.orchestrator.execute(
            self.edit_route,
            plan,
            self.transcript,
            self.transcript_service
        )
        
        assert isinstance(result, ExecutionRejected)
        assert "position" in result.reason.lower()
    
    def test_empty_replacement_text_rejected(self):
        """Test REPLACE with empty text is rejected."""
        plan = EditPlan(
            operation="REPLACE",
            target_segment_id="seg_1",
            position=None,
            text="   ",  # Empty/whitespace only
            rationale="Replace"
        )
        
        result = self.orchestrator.execute(
            self.edit_route,
            plan,
            self.transcript,
            self.transcript_service
        )
        
        assert isinstance(result, ExecutionRejected)
        assert "non-empty text" in result.reason.lower()
    
    def test_invalid_target_never_mutates(self):
        """Test invalid target never mutates transcript."""
        plan = EditPlan(
            operation="DELETE",
            target_segment_id="seg_999",
            position=None,
            text=None,
            rationale="Delete"
        )
        
        original_version = self.transcript.version
        original_length = len(self.transcript.segments)
        
        result = self.orchestrator.execute(
            self.edit_route,
            plan,
            self.transcript,
            self.transcript_service
        )
        
        assert isinstance(result, ExecutionRejected)
        assert self.transcript.version == original_version
        assert len(self.transcript.segments) == original_length

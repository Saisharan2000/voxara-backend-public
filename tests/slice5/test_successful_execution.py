"""
Tests for successful edit execution.

Test bucket: Valid edits that should be applied successfully.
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


class TestSuccessfulExecution:
    """Successful execution test suite."""
    
    def setup_method(self):
        """Setup test fixtures."""
        self.orchestrator = RuleBasedExecutionOrchestrator()
        self.transcript_service = InMemoryTranscriptService()
        
        # Create test transcript
        segments = [
            TranscriptSegment("seg_1", "First sentence", 0.0, 1.0),
            TranscriptSegment("seg_2", "Second sentence", 1.0, 2.0),
            TranscriptSegment("seg_3", "Third sentence", 2.0, 3.0)
        ]
        
        self.transcript = Transcript(
            transcript_id="test_1",
            segments=segments,
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        
        # Create valid EDIT_COMMAND route
        self.edit_route = UtteranceRoute(
            intent=UtteranceIntent.EDIT_COMMAND,
            confidence=0.9,
            signals=["edit_keyword:delete"]
        )
    
    def test_successful_delete(self):
        """Test successful DELETE execution."""
        plan = EditPlan(
            operation="DELETE",
            target_segment_id="seg_3",
            position=None,
            text=None,
            rationale="Delete last segment"
        )
        
        result = self.orchestrator.execute(
            self.edit_route,
            plan,
            self.transcript,
            self.transcript_service
        )
        
        assert isinstance(result, ExecutionSuccess)
        assert result.applied_operation == "DELETE"
        assert len(result.new_transcript.segments) == 2
        assert result.new_transcript.segments[-1].segment_id == "seg_2"
        assert len(result.rationale) > 0
    
    def test_successful_replace(self):
        """Test successful REPLACE execution."""
        plan = EditPlan(
            operation="REPLACE",
            target_segment_id="seg_2",
            position=None,
            text="Replacement text",
            rationale="Replace middle segment"
        )
        
        result = self.orchestrator.execute(
            self.edit_route,
            plan,
            self.transcript,
            self.transcript_service
        )
        
        assert isinstance(result, ExecutionSuccess)
        assert result.applied_operation == "REPLACE"
        assert len(result.new_transcript.segments) == 3
        # Find the replaced segment
        replaced_seg = [s for s in result.new_transcript.segments if s.text == "Replacement text"][0]
        assert replaced_seg is not None
    
    def test_successful_insert(self):
        """Test successful INSERT execution."""
        plan = EditPlan(
            operation="INSERT",
            target_segment_id="seg_1",
            position="AFTER",
            text="Inserted text",
            rationale="Insert after first segment"
        )
        
        result = self.orchestrator.execute(
            self.edit_route,
            plan,
            self.transcript,
            self.transcript_service
        )
        
        assert isinstance(result, ExecutionSuccess)
        assert result.applied_operation == "INSERT"
        assert len(result.new_transcript.segments) == 4
        # Inserted text should be second segment now
        assert result.new_transcript.segments[1].text == "Inserted text"
    
    def test_transcript_version_incremented(self):
        """Test transcript version increments after edit."""
        plan = EditPlan(
            operation="DELETE",
            target_segment_id="seg_1",
            position=None,
            text=None,
            rationale="Delete first"
        )
        
        result = self.orchestrator.execute(
            self.edit_route,
            plan,
            self.transcript,
            self.transcript_service
        )
        
        assert isinstance(result, ExecutionSuccess)
        assert result.new_transcript.version > self.transcript.version
    
    def test_original_transcript_unchanged(self):
        """Test original transcript is not mutated."""
        original_length = len(self.transcript.segments)
        original_version = self.transcript.version
        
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
            self.transcript,
            self.transcript_service
        )
        
        # Original transcript unchanged
        assert len(self.transcript.segments) == original_length
        assert self.transcript.version == original_version
        
        # New transcript different
        assert isinstance(result, ExecutionSuccess)
        assert len(result.new_transcript.segments) != original_length

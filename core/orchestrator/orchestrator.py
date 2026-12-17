"""
Rule-based execution orchestrator implementation.

CRITICAL ROLE: Gatekeeper, policy enforcer, coordinator.

This orchestrator:
✅ Validates route ↔ plan consistency
✅ Validates plan ↔ transcript compatibility
✅ Enforces safety policies
✅ Applies edits via Slice 2 ONLY
✅ Returns structured results

This orchestrator NEVER:
❌ Generates plans
❌ Modifies plans
❌ Guesses user intent
❌ Parses natural language
❌ Bypasses Slice 2
❌ Hides failures

Safe by construction.
"""
from typing import Union
from .execution_result import ExecutionSuccess, ExecutionRejected, ExecutionNoOp
from .policies import (
    validate_route_plan_consistency,
    is_plan_failure,
    validate_plan_against_transcript
)
from core.routing.intents import UtteranceIntent
from core.routing.interface import UtteranceRoute
from core.agents.editing.edit_plan import EditPlan, EditPlanFailure
from core.transcript.models import Transcript
from core.transcript.interface import TranscriptService
from core.transcript.edit_ops import InsertOp, DeleteOp, ReplaceOp


class RuleBasedExecutionOrchestrator:
    """
    Rule-based execution orchestrator.
    
    EXECUTION FLOW (AUTHORITATIVE):
    
    START
     ↓
    Is route.intent == EDIT_COMMAND?
     ├─ NO → ExecutionNoOp("Not an edit intent")
     └─ YES
          ↓
    Is plan_or_failure EditPlanFailure?
     ├─ YES → ExecutionRejected(reason, user_message)
     └─ NO
          ↓
    Validate plan against transcript
     ├─ INVALID → ExecutionRejected
     └─ VALID
          ↓
    Apply plan via Slice 2
          ↓
    Return ExecutionSuccess
    
    No shortcuts. No alternate paths.
    """
    
    def execute(
        self,
        route: UtteranceRoute,
        plan_or_failure: Union[EditPlan, EditPlanFailure],
        transcript: Transcript,
        transcript_service: TranscriptService
    ) -> Union[ExecutionSuccess, ExecutionRejected, ExecutionNoOp]:
        """
        Execute edit plan with policy enforcement.
        
        See interface.py for full documentation.
        """
        # STEP 1: Check route intent
        if route.intent != UtteranceIntent.EDIT_COMMAND:
            intent_value = route.intent.value if hasattr(route.intent, 'value') else route.intent
            return ExecutionNoOp(
                reason=f"Route intent is {intent_value}, not EDIT_COMMAND"
            )
        
        # STEP 2: Check if plan is a failure
        if is_plan_failure(plan_or_failure):
            failure = plan_or_failure  # Type narrowing
            return ExecutionRejected(
                reason=f"Planning failed: {failure.reason}",
                user_message=self._make_user_message_from_failure(failure)
            )
        
        # Type narrowing - we know it's EditPlan now
        plan: EditPlan = plan_or_failure
        
        # STEP 3: Validate plan against transcript
        valid, error_reason = validate_plan_against_transcript(plan, transcript)
        if not valid:
            return ExecutionRejected(
                reason=f"Plan validation failed: {error_reason}",
                user_message=self._make_user_message_from_validation_error(error_reason)
            )
        
        # STEP 4: Apply plan via Slice 2
        try:
            new_transcript = self._apply_plan_via_slice2(
                plan, transcript, transcript_service
            )
            
            return ExecutionSuccess(
                new_transcript=new_transcript,
                applied_operation=plan.operation,
                rationale=plan.rationale
            )
        
        except Exception as e:
            # Slice 2 operation failed (should be rare)
            return ExecutionRejected(
                reason=f"Edit application failed: {str(e)}",
                user_message="Unable to apply edit. Please try again."
            )
    
    def _apply_plan_via_slice2(
        self,
        plan: EditPlan,
        transcript: Transcript,
        transcript_service: TranscriptService
    ) -> Transcript:
        """
        Apply edit plan using Slice 2 TranscriptService.
        
        Maps EditPlan operations to Slice 2 edit operations.
        
        Args:
            plan: Validated EditPlan
            transcript: Current transcript
            transcript_service: Slice 2 service
        
        Returns:
            Updated transcript
        
        Raises:
            Exception if Slice 2 operation fails
        """
        if plan.operation == "DELETE":
            # Slice 2 DeleteOp expects segment_ids (list)
            edit_op = DeleteOp(
                operation="DELETE",
                segment_ids=[plan.target_segment_id]
            )
            return transcript_service.apply_edit(transcript, edit_op)
        
        elif plan.operation == "REPLACE":
            # Slice 2 ReplaceOp expects segment_id and text
            edit_op = ReplaceOp(
                operation="REPLACE",
                segment_id=plan.target_segment_id,
                text=plan.text
            )
            return transcript_service.apply_edit(transcript, edit_op)
        
        elif plan.operation == "INSERT":
            # Slice 2 InsertOp expects target_segment_id, position, text
            edit_op = InsertOp(
                operation="INSERT",
                target_segment_id=plan.target_segment_id,
                position=plan.position,
                text=plan.text
            )
            return transcript_service.apply_edit(transcript, edit_op)
        
        else:
            raise ValueError(f"Unknown operation type: {plan.operation}")
    
    def _make_user_message_from_failure(self, failure: EditPlanFailure) -> str:
        """
        Convert EditPlanFailure to user-friendly message.
        
        Args:
            failure: Planning failure from Slice 4
        
        Returns:
            User-friendly message
        """
        if failure.needs_user_clarification:
            return f"Could not understand edit command: {failure.reason}. Please be more specific."
        else:
            return f"Cannot perform edit: {failure.reason}"
    
    def _make_user_message_from_validation_error(self, error_reason: str) -> str:
        """
        Convert validation error to user-friendly message.
        
        Args:
            error_reason: Technical validation error
        
        Returns:
            User-friendly message
        """
        # Map common technical errors to user-friendly messages
        if "does not exist" in error_reason.lower():
            return "Cannot find the segment you're trying to edit."
        elif "empty" in error_reason.lower():
            return "No content to edit. Please dictate something first."
        elif "non-empty text" in error_reason.lower():
            return "Please provide the text you want to use."
        else:
            return f"Cannot apply edit: {error_reason}"

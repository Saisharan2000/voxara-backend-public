"""
Execution orchestrator interface contract.

Orchestrator is the gatekeeper - it validates, enforces policies, and coordinates.
It does NOT generate plans, parse language, or make intelligent decisions.
"""
from typing import Protocol, Union
from .execution_result import ExecutionSuccess, ExecutionRejected, ExecutionNoOp
from core.routing.interface import UtteranceRoute
from core.agents.editing.edit_plan import EditPlan, EditPlanFailure
from core.transcript.models import Transcript
from core.transcript.interface import TranscriptService


class ExecutionOrchestrator(Protocol):
    """
    Protocol for execution orchestrator.
    
    DESIGN CONSTRAINTS:
    - Validates route ↔ plan consistency
    - Validates plan ↔ transcript compatibility
    - Enforces safety policies
    - Applies edits via Slice 2 ONLY
    - Returns structured results
    - Never generates or modifies plans
    - Never parses natural language
    - Deterministic behavior
    
    The orchestrator's job:
    1. Check if route intent is EDIT_COMMAND
    2. Check if plan is failure or success
    3. Validate plan against transcript
    4. Apply edit via TranscriptService
    5. Return structured result
    
    OR reject/no-op with clear reason.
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
        
        EXECUTION FLOW (LOCKED):
        
        1. Is route.intent == EDIT_COMMAND?
           NO  → ExecutionNoOp("Not an edit intent")
           YES → Continue
        
        2. Is plan_or_failure EditPlanFailure?
           YES → ExecutionRejected(reason, user_message)
           NO  → Continue
        
        3. Validate plan against transcript
           INVALID → ExecutionRejected
           VALID   → Continue
        
        4. Apply plan via Slice 2
           → ExecutionSuccess
        
        No shortcuts. No alternate paths.
        
        Args:
            route: Classification result from Slice 3B
            plan_or_failure: Plan or failure from Slice 4
            transcript: Current transcript state (read for validation)
            transcript_service: Slice 2 service (for applying edits)
        
        Returns:
            ExecutionSuccess: Edit applied successfully
            ExecutionRejected: Policy prevented execution
            ExecutionNoOp: Nothing to do (not an edit)
        
        GUARANTEES:
        - Transcript mutated ONLY via transcript_service
        - Transcript NEVER mutated on rejection/no-op
        - Always returns one of three result types
        - Deterministic (same inputs → same outputs)
        - Auditable (results contain rationale)
        
        Examples:
        
        SUCCESS:
        route.intent = EDIT_COMMAND
        plan = EditPlan(DELETE, seg_3, ...)
        → ExecutionSuccess(new_transcript, "DELETE", rationale)
        
        REJECTION (Plan Failure):
        route.intent = EDIT_COMMAND
        plan = EditPlanFailure("Ambiguous target")
        → ExecutionRejected("Planning failed: ...", "Please clarify...")
        
        REJECTION (Invalid Target):
        route.intent = EDIT_COMMAND
        plan = EditPlan(DELETE, seg_999, ...)  # seg_999 doesn't exist
        → ExecutionRejected("Target segment not found", "Cannot find segment")
        
        NO-OP:
        route.intent = DICTATION
        plan = any
        → ExecutionNoOp("Route intent is DICTATION, not EDIT_COMMAND")
        """
        ...

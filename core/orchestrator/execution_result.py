"""
Execution result contracts for Slice 5.

Orchestrator must return exactly one of three results:
- ExecutionSuccess: Edit applied successfully
- ExecutionRejected: Edit rejected by policy
- ExecutionNoOp: Nothing to do (not an edit intent)

No silent failures. No ambiguity.
"""
from dataclasses import dataclass
from core.transcript.models import Transcript


@dataclass(frozen=True)
class ExecutionSuccess:
    """
    Successful edit execution.
    
    Returned when:
    - Route intent is EDIT_COMMAND
    - Plan is valid EditPlan (not failure)
    - Plan validates against transcript
    - Slice 2 applies edit successfully
    
    Contains:
    - new_transcript: Updated transcript after edit
    - applied_operation: Operation type (DELETE/REPLACE/INSERT)
    - rationale: Human-readable explanation
    """
    
    new_transcript: Transcript
    """The transcript after edit was applied."""
    
    applied_operation: str
    """The operation that was applied (DELETE/REPLACE/INSERT)."""
    
    rationale: str
    """
    Human-readable explanation of what was done.
    
    Used for:
    - User feedback
    - Audit logs
    - Analytics
    - Debugging
    """


@dataclass(frozen=True)
class ExecutionRejected:
    """
    Edit execution rejected by policy.
    
    Returned when:
    - Plan is EditPlanFailure
    - Route intent doesn't match plan
    - Plan validation fails (invalid target, etc.)
    - Policy rules prevent execution
    
    Contains:
    - reason: Technical explanation (for logging)
    - user_message: User-friendly message (for UI)
    
    CRITICAL: Transcript is NEVER mutated when rejected.
    """
    
    reason: str
    """
    Technical reason for rejection.
    
    Examples:
    - "Target segment ID does not exist"
    - "Route intent is not EDIT_COMMAND"
    - "Plan validation failed: empty replacement text"
    
    Used for logging and debugging.
    """
    
    user_message: str
    """
    User-friendly message for UI display.
    
    Examples:
    - "Cannot find the segment you're trying to edit"
    - "Please provide more specific edit command"
    - "Unable to apply edit - please try again"
    
    Should be actionable when possible.
    """


@dataclass(frozen=True)
class ExecutionNoOp:
    """
    No operation performed (nothing to do).
    
    Returned when:
    - Route intent is not EDIT_COMMAND
    - This is a dictation, query, or app command
    - No edit was expected
    
    Contains:
    - reason: Explanation of why no operation was performed
    
    This is NOT a failure - it's expected behavior for non-edit intents.
    """
    
    reason: str
    """
    Explanation of why no operation was performed.
    
    Examples:
    - "Route intent is DICTATION, not EDIT_COMMAND"
    - "Route intent is KNOWLEDGE_QUERY, not EDIT_COMMAND"
    - "Route intent is APP_COMMAND, not EDIT_COMMAND"
    
    Used for telemetry and debugging.
    """

"""
Policy rules for execution orchestrator.

These rules are LOCKED - they enforce safety and consistency.
Do not modify without extreme care.
"""
from typing import Optional
from core.routing.intents import UtteranceIntent
from core.routing.interface import UtteranceRoute
from core.agents.editing.edit_plan import EditPlan, EditPlanFailure
from core.transcript.models import Transcript


# ============================================================================
# RULE A — Route ↔ Plan Consistency
# ============================================================================

def validate_route_plan_consistency(
    route: UtteranceRoute,
    plan_or_failure: EditPlan | EditPlanFailure
) -> tuple[bool, Optional[str]]:
    """
    Validate that route intent matches plan type.
    
    POLICY:
    - Only EDIT_COMMAND routes may have EditPlan
    - Other intents must not trigger edits
    
    Args:
        route: Classification from Slice 3B
        plan_or_failure: Plan or failure from Slice 4
    
    Returns:
        (valid, error_reason)
        - (True, None) if consistent
        - (False, reason) if inconsistent
    """
    # Only EDIT_COMMAND routes are allowed to have edit plans
    if route.intent != UtteranceIntent.EDIT_COMMAND:
        return False, f"Route intent is {route.intent.value}, not EDIT_COMMAND"
    
    # If we get here, route is EDIT_COMMAND
    # This is consistent whether plan is EditPlan or EditPlanFailure
    return True, None


# ============================================================================
# RULE B — PlanFailure Handling
# ============================================================================

def is_plan_failure(plan_or_failure: EditPlan | EditPlanFailure) -> bool:
    """
    Check if agent returned a failure instead of a plan.
    
    POLICY:
    - EditPlanFailure must never be applied
    - Failure reason must be surfaced to user
    
    Args:
        plan_or_failure: Result from Slice 4
    
    Returns:
        True if failure, False if valid plan
    """
    return isinstance(plan_or_failure, EditPlanFailure)


# ============================================================================
# RULE C — Plan ↔ Transcript Validity
# ============================================================================

def validate_plan_against_transcript(
    plan: EditPlan,
    transcript: Transcript
) -> tuple[bool, Optional[str]]:
    """
    Validate that plan can be safely applied to transcript.
    
    POLICY:
    - Target segment ID must exist
    - Insert position must be valid
    - Replace text must be non-empty
    - Delete target must exist
    
    Args:
        plan: Valid EditPlan (not failure)
        transcript: Current transcript state
    
    Returns:
        (valid, error_reason)
        - (True, None) if valid
        - (False, reason) if invalid
    """
    # Check if transcript is empty
    if not transcript.segments:
        return False, "Transcript is empty, cannot apply edit"
    
    # Build segment ID lookup
    segment_ids = {seg.segment_id for seg in transcript.segments}
    
    # Validate target segment exists
    if plan.target_segment_id and plan.target_segment_id not in segment_ids:
        return False, f"Target segment {plan.target_segment_id} does not exist in transcript"
    
    # Operation-specific validation
    if plan.operation == "DELETE":
        # Target must exist (already checked above)
        if not plan.target_segment_id:
            return False, "DELETE operation requires target_segment_id"
    
    elif plan.operation == "REPLACE":
        # Target must exist and replacement text must be non-empty
        if not plan.target_segment_id:
            return False, "REPLACE operation requires target_segment_id"
        if not plan.text or not plan.text.strip():
            return False, "REPLACE operation requires non-empty text"
    
    elif plan.operation == "INSERT":
        # Target must exist, position must be specified, text must be non-empty
        if not plan.target_segment_id:
            return False, "INSERT operation requires target_segment_id"
        if not plan.position:
            return False, "INSERT operation requires position (BEFORE/AFTER)"
        if plan.position not in ["BEFORE", "AFTER"]:
            return False, f"INSERT position must be BEFORE or AFTER, got {plan.position}"
        if not plan.text or not plan.text.strip():
            return False, "INSERT operation requires non-empty text"
    
    else:
        return False, f"Unknown operation type: {plan.operation}"
    
    # All validations passed
    return True, None


# ============================================================================
# RULE D — Single Mutation Guarantee
# ============================================================================

# This rule is enforced by the orchestrator's execute() method:
# - Only one plan is processed per call
# - Only one Slice 2 operation is invoked
# - No batching, no retries
# (No helper function needed - architectural constraint)


# ============================================================================
# RULE E — Deterministic Behavior
# ============================================================================

# This rule is enforced by implementation:
# - No randomness
# - No timestamps in logic (only in Slice 2 for audit)
# - Same inputs → same outputs
# (No helper function needed - implementation constraint)

"""
Edit plan contracts for Slice 4.

CRITICAL DESIGN:
- Edit plans are PROPOSALS only
- They map 1:1 to Slice 2 edit operations
- They do NOT mutate transcripts
- They can explicitly fail (no silent guessing)

This separation is non-negotiable.
"""
from dataclasses import dataclass
from typing import Literal, Optional


@dataclass(frozen=True)
class EditPlan:
    """
    Structured edit plan proposed by editing agent.
    
    Maps 1:1 to Slice 2 edit operations (InsertOp, DeleteOp, ReplaceOp).
    
    DESIGN RULES:
    - One operation only
    - Explicit target segment
    - Human-readable rationale
    - Immutable (frozen)
    
    This is a PROPOSAL. Slice 2 decides if it's valid and applies it.
    """
    
    operation: Literal["INSERT", "DELETE", "REPLACE"]
    """The type of edit operation to perform."""
    
    target_segment_id: Optional[str]
    """
    Target segment for the operation.
    - DELETE: segment to delete
    - REPLACE: segment to replace
    - INSERT: reference segment for position
    """
    
    position: Optional[Literal["BEFORE", "AFTER"]]
    """
    Position relative to target_segment_id.
    Only used for INSERT operations.
    None for DELETE and REPLACE.
    """
    
    text: Optional[str]
    """
    Text content for the operation.
    - INSERT: text to insert
    - REPLACE: replacement text
    - DELETE: None
    """
    
    rationale: str
    """
    Human-readable explanation of why this plan was chosen.
    Used for:
    - Debugging
    - Audit trails
    - User confirmation dialogs
    - Analytics
    """
    
    def __post_init__(self):
        """Validate plan consistency."""
        if self.operation == "INSERT":
            if self.position is None:
                raise ValueError("INSERT requires position (BEFORE/AFTER)")
            if self.text is None:
                raise ValueError("INSERT requires text")
        
        elif self.operation == "REPLACE":
            if self.text is None:
                raise ValueError("REPLACE requires text")
            if self.position is not None:
                raise ValueError("REPLACE does not use position")
        
        elif self.operation == "DELETE":
            if self.text is not None:
                raise ValueError("DELETE does not use text")
            if self.position is not None:
                raise ValueError("DELETE does not use position")


@dataclass(frozen=True)
class EditPlanFailure:
    """
    Explicit failure when editing agent cannot generate a safe plan.
    
    CRITICAL: This prevents hallucinated edits.
    Better to fail explicitly than guess wrong.
    
    Examples of valid failures:
    - "No target segment found"
    - "Ambiguous edit request"
    - "Transcript is empty"
    - "Multiple operations requested (needs clarification)"
    """
    
    reason: str
    """
    Clear explanation of why planning failed.
    Should be shown to user for clarification.
    """
    
    needs_user_clarification: bool
    """
    Whether failure requires user to rephrase/clarify.
    
    True: User can fix by being more specific
    False: System limitation (e.g., empty transcript)
    """

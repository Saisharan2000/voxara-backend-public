"""
Editing agent interface contract.

CRITICAL SEPARATION:
- Agent PROPOSES edits (generates plans)
- Slice 2 APPLIES edits (mutates transcripts)

This separation prevents:
- Silent corruption
- Hallucinated edits
- Unauditable changes
- Undo/redo breakage
"""
from typing import Protocol, Union
from .edit_plan import EditPlan, EditPlanFailure
from core.transcript.models import Transcript


class EditingAgent(Protocol):
    """
    Protocol for voice command editing agents.
    
    DESIGN CONSTRAINTS:
    - Single method (generate_plan)
    - No side effects
    - No state
    - No transcript mutation
    - No LLM calls (yet - can be added as implementation detail)
    
    The agent's job:
    1. Parse utterance text
    2. Inspect transcript (read-only)
    3. Identify target segment
    4. Choose operation type
    5. Extract relevant text
    6. Generate plan with rationale
    
    OR fail explicitly if unsafe/ambiguous.
    """
    
    def generate_plan(
        self,
        utterance_text: str,
        transcript: Transcript,
        router_signals: list[str]
    ) -> Union[EditPlan, EditPlanFailure]:
        """
        Generate a structured edit plan from a voice command.
        
        MUST ENFORCE:
        - One operation per plan
        - Explicit or inferable target only
        - Deterministic target resolution
        - No guessing on ambiguity
        
        Args:
            utterance_text: Post-processed user command (from Slice 1)
            transcript: Current transcript state (READ-ONLY)
            router_signals: Signals from Slice 3B router (for debugging/confidence)
        
        Returns:
            EditPlan: Valid edit proposal
            OR
            EditPlanFailure: Explicit failure with reason
        
        Examples:
        
        SUCCESS CASES:
        
        "Delete the last sentence"
        → EditPlan(DELETE, target=last_segment_id, rationale="...")
        
        "Replace this with quarterly revenue"
        → EditPlan(REPLACE, target=current_segment_id, text="quarterly revenue", ...)
        
        "Insert heading before this"
        → EditPlan(INSERT, target=segment_id, position=BEFORE, text="heading", ...)
        
        FAILURE CASES:
        
        "Fix that"
        → EditPlanFailure("Ambiguous target reference", needs_clarification=True)
        
        "Delete the sentence about contracts"
        → EditPlanFailure("Cannot identify specific target segment", needs_clarification=True)
        
        (empty transcript)
        → EditPlanFailure("Transcript is empty", needs_clarification=False)
        
        FORBIDDEN:
        - Guessing user intent
        - Applying edits directly
        - Generating multiple operations
        - Rewriting content freely
        - Silent failures
        """
        ...

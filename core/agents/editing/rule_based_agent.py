"""
Rule-based editing agent implementation.

CRITICAL DESIGN CONSTRAINTS:
✅ Generates plans ONLY (never applies edits)
✅ Deterministic (same input → same output)
✅ Prefers failure over guessing
✅ One operation per plan
✅ Explicit rationale required

❌ No transcript mutation
❌ No Slice 2 calls
❌ No LLMs
❌ No state
❌ No multiple operations
❌ No fuzzy matching

Safe by construction.
"""
import re
from typing import Optional, Union, List
from .edit_plan import EditPlan, EditPlanFailure
from core.transcript.models import Transcript, TranscriptSegment


# ============================================================================
# PRIVATE HELPERS (utilities only)
# ============================================================================

def _normalize(text: str) -> str:
    """
    Normalize text for pattern matching.
    
    Rules:
    - Lowercase
    - Collapse whitespace
    - No stemming
    - No fuzzy matching
    """
    return re.sub(r"\s+", " ", text.strip().lower())


def _tokens(text: str) -> List[str]:
    """Extract tokens from normalized text."""
    return re.findall(r"[a-z']+", text)


# ============================================================================
# TARGET RESOLUTION (critical for safety)
# ============================================================================

def _resolve_last_segment(transcript: Transcript) -> Optional[TranscriptSegment]:
    """
    Resolve the last segment in transcript.
    
    Returns None if transcript is empty.
    No guessing, no fuzzy matching.
    """
    if not transcript.segments:
        return None
    return transcript.segments[-1]


def _resolve_first_segment(transcript: Transcript) -> Optional[TranscriptSegment]:
    """
    Resolve the first segment in transcript.
    
    Returns None if transcript is empty.
    """
    if not transcript.segments:
        return None
    return transcript.segments[0]


# ============================================================================
# DELETE PLANNING (safest operation - implement first)
# ============================================================================

def _plan_delete(text_norm: str, transcript: Transcript) -> Optional[Union[EditPlan, EditPlanFailure]]:
    """
    Plan DELETE operation.
    
    Triggers: "delete", "remove"
    Target: Last segment only (for now)
    
    Returns:
    - EditPlan if valid
    - EditPlanFailure if cannot plan safely
    - None if not a delete command
    """
    if "delete" not in text_norm and "remove" not in text_norm:
        return None
    
    # Empty transcript check
    target = _resolve_last_segment(transcript)
    if not target:
        return EditPlanFailure(
            reason="Transcript is empty, nothing to delete",
            needs_user_clarification=False
        )
    
    return EditPlan(
        operation="DELETE",
        target_segment_id=target.segment_id,
        position=None,
        text=None,
        rationale="User requested deletion of the last segment"
    )


# ============================================================================
# REPLACE PLANNING (more dangerous - be strict)
# ============================================================================

def _extract_replace_text(text_norm: str) -> Optional[str]:
    """
    Extract replacement text from "replace X with Y" pattern.
    
    Only supports explicit "with" pattern.
    Returns None if pattern not found.
    """
    if " with " not in text_norm:
        return None
    
    parts = text_norm.split(" with ", 1)
    if len(parts) < 2:
        return None
    
    replacement = parts[1].strip()
    return replacement if replacement else None


def _plan_replace(text_norm: str, transcript: Transcript) -> Optional[Union[EditPlan, EditPlanFailure]]:
    """
    Plan REPLACE operation.
    
    Triggers: "replace", "change"
    Pattern: "replace X with Y" or "change X to Y"
    Target: Last segment only (for now)
    
    Returns:
    - EditPlan if valid
    - EditPlanFailure if missing replacement text or empty transcript
    - None if not a replace command
    """
    if "replace" not in text_norm and "change" not in text_norm:
        return None
    
    # Extract replacement text
    replacement = _extract_replace_text(text_norm)
    
    # Handle "change X to Y" pattern
    if not replacement and " to " in text_norm:
        parts = text_norm.split(" to ", 1)
        if len(parts) >= 2:
            replacement = parts[1].strip()
    
    if not replacement:
        return EditPlanFailure(
            reason="Replace command missing replacement text",
            needs_user_clarification=True
        )
    
    # Empty transcript check
    target = _resolve_last_segment(transcript)
    if not target:
        return EditPlanFailure(
            reason="Transcript is empty, nothing to replace",
            needs_user_clarification=False
        )
    
    return EditPlan(
        operation="REPLACE",
        target_segment_id=target.segment_id,
        position=None,
        text=replacement,
        rationale="User requested replacement of the last segment"
    )


# ============================================================================
# INSERT PLANNING (safest when explicit)
# ============================================================================

def _extract_insert_text(text_norm: str) -> Optional[str]:
    """
    Extract text to insert from command.
    
    Patterns:
    - "insert X"
    - "add X"
    
    Returns text after keyword, or None if not found.
    """
    if "insert" in text_norm:
        parts = text_norm.split("insert", 1)
        if len(parts) >= 2:
            text = parts[1].strip()
            return text if text else None
    
    if "add" in text_norm:
        parts = text_norm.split("add", 1)
        if len(parts) >= 2:
            text = parts[1].strip()
            return text if text else None
    
    return None


def _plan_insert(text_norm: str, transcript: Transcript) -> Optional[Union[EditPlan, EditPlanFailure]]:
    """
    Plan INSERT operation.
    
    Triggers: "insert", "add"
    Position: AFTER last segment (for now)
    
    Returns:
    - EditPlan if valid
    - EditPlanFailure if missing text or empty transcript
    - None if not an insert command
    """
    if "insert" not in text_norm and "add" not in text_norm:
        return None
    
    # Extract text to insert
    insert_text = _extract_insert_text(text_norm)
    if not insert_text:
        return EditPlanFailure(
            reason="Insert command missing text to insert",
            needs_user_clarification=True
        )
    
    # Need reference segment for position
    target = _resolve_last_segment(transcript)
    if not target:
        return EditPlanFailure(
            reason="Transcript is empty, cannot infer insertion point",
            needs_user_clarification=True
        )
    
    return EditPlan(
        operation="INSERT",
        target_segment_id=target.segment_id,
        position="AFTER",
        text=insert_text,
        rationale="User requested insertion after the last segment"
    )


# ============================================================================
# PUBLIC AGENT IMPLEMENTATION
# ============================================================================

class RuleBasedEditingAgent:
    """
    Rule-based editing agent - generates edit plans from voice commands.
    
    DESIGN GUARANTEES:
    - Deterministic (same input → same output)
    - Plan-only (never applies edits)
    - Explicit failures (no guessing)
    - One operation per plan
    - Auditable (rationale required)
    
    FORBIDDEN:
    - No transcript mutation
    - No Slice 2 calls
    - No LLMs
    - No state
    - No multiple operations
    - No fuzzy matching
    
    Current capabilities:
    - DELETE: last segment
    - REPLACE: last segment with explicit text
    - INSERT: after last segment
    
    Future enhancements (after freeze):
    - Context-aware targeting ("this", "that")
    - Semantic search for targets
    - LLM-enhanced parsing
    - Multi-operation planning
    """
    
    def generate_plan(
        self,
        utterance_text: str,
        transcript: Transcript,
        router_signals: list[str]
    ) -> Union[EditPlan, EditPlanFailure]:
        """
        Generate edit plan from voice command.
        
        Precedence order (LOCKED):
        1. DELETE
        2. REPLACE
        3. INSERT
        4. FAILURE (if none match)
        
        Args:
            utterance_text: Post-processed user command (from Slice 1)
            transcript: Current transcript state (READ-ONLY)
            router_signals: Signals from Slice 3B (for debugging/analytics)
        
        Returns:
            EditPlan: Valid edit proposal
            OR
            EditPlanFailure: Explicit failure with reason
        
        Never returns None. Never raises exceptions for user input.
        """
        text_norm = _normalize(utterance_text)
        
        # Try each operation planner in strict order
        # First match wins - return immediately
        for planner in (_plan_delete, _plan_replace, _plan_insert):
            result = planner(text_norm, transcript)
            if result is not None:
                return result
        
        # No planner matched - fail explicitly
        return EditPlanFailure(
            reason="Unable to safely infer edit operation",
            needs_user_clarification=True
        )

"""
Intent taxonomy for utterance classification.

This taxonomy is STABLE and LOCKED.
Everything else in the system depends on it.

Rules:
- No "maybe" intents
- No compound intents
- No hierarchy (yet)
"""
from enum import Enum


class UtteranceIntent(Enum):
    """
    Canonical intent classification for spoken utterances.
    
    Each intent represents a distinct user goal.
    """
    
    DICTATION = "DICTATION"
    """
    User is dictating content to be transcribed.
    
    Examples:
    - "This meeting discussed quarterly revenue"
    - "The patient presented with shortness of breath"
    
    Detected when:
    - No command verbs present
    - Sentence looks like content, not instruction
    - Default intent when nothing else matches
    """
    
    EDIT_COMMAND = "EDIT_COMMAND"
    """
    User is commanding an edit to existing text.
    
    Examples:
    - "Delete the last sentence"
    - "Rewrite this paragraph more formally"
    - "Replace contract with agreement"
    
    Detected when:
    - Imperatives referring to existing text
    - Keywords: delete, remove, replace, change, rewrite, insert, fix
    """
    
    KNOWLEDGE_QUERY = "KNOWLEDGE_QUERY"
    """
    User is asking a question or seeking information.
    
    Examples:
    - "What did I say about contracts yesterday?"
    - "Explain this section"
    - "Summarize the meeting"
    
    Detected when:
    - Question structure (what/why/how/explain)
    - Knowledge-seeking verbs: summarize, find, search
    """
    
    APP_COMMAND = "APP_COMMAND"
    """
    User is controlling the application itself.
    
    Examples:
    - "Undo that"
    - "Export this transcript"
    - "Stop listening"
    
    Detected when:
    - App-level control phrases
    - Keywords: undo, redo, export, switch mode, start, stop
    """
    
    UNKNOWN = "UNKNOWN"
    """
    Intent cannot be determined with sufficient confidence.
    
    Returned when:
    - Conflicting signals
    - Low confidence
    - Too short or ambiguous
    
    This is intentional safety, not failure.
    """

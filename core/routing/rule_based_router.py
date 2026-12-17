"""
Rule-based utterance router implementation.

Deterministically classifies post-processed utterances into intents.

Ground rules enforced:
✅ Pure (same input → same output)
✅ Prefer UNKNOWN over guessing
✅ Emit signals explaining decisions
✅ Return one intent only

❌ No execution
❌ No state
❌ No side effects
❌ No LLMs/embeddings
❌ No probabilistic ML
"""
import re
from typing import List, Tuple
from .intents import UtteranceIntent
from .interface import UtteranceRoute


# Keyword sets (constants only - conservative lists)
APP_COMMAND_KEYWORDS = {
    "undo", "redo", "export", "save", "start", "stop",
    "pause", "resume", "switch", "mode"
}

EDIT_COMMAND_KEYWORDS = {
    "delete", "remove", "replace", "change", "rewrite",
    "insert", "fix", "correct", "edit"
}

KNOWLEDGE_QUERY_STARTERS = {
    "what", "why", "how", "when", "where", "who", "explain", "summarize"
}

KNOWLEDGE_QUERY_PHRASES = {
    "search", "find", "look up", "what did i say", "my notes"
}

MIN_TEXT_LEN = 3


def _normalize(text: str) -> str:
    """
    Normalize text for classification.
    
    Rules:
    - Lowercase
    - Collapse whitespace
    - No stemming
    - No language-specific logic yet
    
    Args:
        text: Raw text
        
    Returns:
        str: Normalized text
    """
    return re.sub(r"\s+", " ", text.strip().lower())


def _tokens(text: str) -> List[str]:
    """
    Extract tokens from normalized text.
    
    Args:
        text: Normalized text
        
    Returns:
        list: Token list
    """
    return re.findall(r"[a-z']+", text)


def _is_app_command(text_norm: str, tokens: List[str]) -> Tuple[bool, float, List[str]]:
    """
    Detect APP_COMMAND intent.
    
    Highest priority - short commands must not be misclassified.
    
    Args:
        text_norm: Normalized text
        tokens: Token list
        
    Returns:
        tuple: (found, confidence, signals)
    """
    hits = [t for t in tokens if t in APP_COMMAND_KEYWORDS]
    if hits:
        return True, 0.9, [f"app_keyword:{h}" for h in hits]
    return False, 0.0, []


def _is_edit_command(text_norm: str, tokens: List[str]) -> Tuple[bool, float, List[str]]:
    """
    Detect EDIT_COMMAND intent.
    
    Args:
        text_norm: Normalized text
        tokens: Token list
        
    Returns:
        tuple: (found, confidence, signals)
    """
    hits = [t for t in tokens if t in EDIT_COMMAND_KEYWORDS]
    if hits:
        return True, 0.8, [f"edit_keyword:{h}" for h in hits]
    return False, 0.0, []


def _is_knowledge_query(text_norm: str, tokens: List[str]) -> Tuple[bool, float, List[str]]:
    """
    Detect KNOWLEDGE_QUERY intent.
    
    Args:
        text_norm: Normalized text
        tokens: Token list
        
    Returns:
        tuple: (found, confidence, signals)
    """
    # Check question starters
    if tokens and tokens[0] in KNOWLEDGE_QUERY_STARTERS:
        return True, 0.8, [f"question_starter:{tokens[0]}"]
    
    # Check knowledge phrases
    for phrase in KNOWLEDGE_QUERY_PHRASES:
        if phrase in text_norm:
            return True, 0.7, [f"knowledge_phrase:{phrase}"]
    
    return False, 0.0, []


class RuleBasedUtteranceRouter:
    """
    Rule-based utterance classifier.
    
    Precedence order (LOCKED):
    1. APP_COMMAND
    2. EDIT_COMMAND (requires active transcript)
    3. KNOWLEDGE_QUERY
    4. DICTATION (default)
    5. UNKNOWN (if too short/ambiguous)
    
    No execution. No state. No side effects.
    """
    
    def classify(
        self,
        text: str,
        language: str,
        has_active_transcript: bool = False
    ) -> UtteranceRoute:
        """
        Classify utterance intent.
        
        Strict precedence order enforced.
        Prefers UNKNOWN over guessing.
        
        Args:
            text: Processed text from Slice 1
            language: Detected language code
            has_active_transcript: Whether user has active transcript
            
        Returns:
            UtteranceRoute: Classification result
        """
        text_norm = _normalize(text)
        tokens = _tokens(text_norm)
        
        # Too short → UNKNOWN
        if len(text_norm) < MIN_TEXT_LEN:
            return UtteranceRoute(
                intent=UtteranceIntent.UNKNOWN,
                confidence=0.4,
                signals=["too_short"]
            )
        
        # 1. APP_COMMAND (highest priority)
        found, conf, sig = _is_app_command(text_norm, tokens)
        if found:
            return UtteranceRoute(
                intent=UtteranceIntent.APP_COMMAND,
                confidence=conf,
                signals=sig
            )
        
        # 2. EDIT_COMMAND (gated by has_active_transcript)
        found, conf, sig = _is_edit_command(text_norm, tokens)
        if found and has_active_transcript:
            return UtteranceRoute(
                intent=UtteranceIntent.EDIT_COMMAND,
                confidence=conf,
                signals=sig
            )
        
        # 3. KNOWLEDGE_QUERY
        found, conf, sig = _is_knowledge_query(text_norm, tokens)
        if found:
            return UtteranceRoute(
                intent=UtteranceIntent.KNOWLEDGE_QUERY,
                confidence=conf,
                signals=sig
            )
        
        # 4. DICTATION (default)
        if tokens:
            return UtteranceRoute(
                intent=UtteranceIntent.DICTATION,
                confidence=0.6,
                signals=["default_dictation"]
            )
        
        # 5. UNKNOWN (no tokens or high ambiguity)
        return UtteranceRoute(
            intent=UtteranceIntent.UNKNOWN,
            confidence=0.5,
            signals=["no_tokens"]
        )

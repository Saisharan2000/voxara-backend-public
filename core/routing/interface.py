"""
Utterance router interface and contracts.

The router classifies what the user intends to do, and nothing else.

What the router is responsible for:
✅ Intent classification
✅ Confidence scoring
✅ Lightweight feature extraction
✅ Deterministic output

What the router MUST NOT do:
❌ Modify transcripts
❌ Call TranscriptService
❌ Perform edits
❌ Query knowledge
❌ Call LLMs
❌ Store history
❌ Trigger side effects

If it acts, it's wrong.
"""
from typing import Protocol
from dataclasses import dataclass
from .intents import UtteranceIntent


@dataclass(frozen=True)
class UtteranceRoute:
    """
    Router output contract.
    
    Why signals matter:
    - Debugging
    - Analytics
    - Future training
    - Explaining decisions
    
    Never drop the signals field.
    """
    intent: UtteranceIntent
    confidence: float  # 0.0 - 1.0
    signals: list[str]  # Why we chose this intent
    
    def __post_init__(self):
        """Validate confidence range."""
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError(f"Confidence must be 0.0-1.0, got {self.confidence}")


class UtteranceRouter(Protocol):
    """
    Utterance classification router.
    
    Classification strategy (V2 SAFE MODE):
    🚫 NOT doing (yet):
    - No LLM classification
    - No embeddings
    - No probabilistic magic
    - No datasets at runtime
    
    ✅ ARE doing:
    - Rule-based + pattern-based heuristics
    - Deliberately conservative
    - Deterministic
    - Testable
    - Debuggable
    - No hallucinations
    - Easy to evolve later
    
    LLMs can be added after this is stable.
    """
    
    def classify(
        self,
        text: str,
        language: str,
        has_active_transcript: bool = False
    ) -> UtteranceRoute:
        """
        Classify utterance intent.
        
        Router input contract:
        - text: from Slice 1 postprocess
        - language: detected language
        - has_active_transcript: read-only context hint
        
        Context is read-only hints, not state.
        
        Args:
            text: Processed text from Slice 1
            language: Detected language code
            has_active_transcript: Whether user has active transcript
            
        Returns:
            UtteranceRoute: Classification result with confidence and signals
        """
        ...


# Confidence scoring guide (simple & honest):
# Do not fake probabilities.
#
# 0.9 → clear command
# 0.7 → strong pattern match
# 0.5 → weak but plausible
# <0.5 → UNKNOWN
#
# Confidence reflects router certainty, not correctness.

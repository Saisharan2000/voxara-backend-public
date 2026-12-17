"""
Slice 13 — Clarification Generation

Generates clarifying questions when ambiguity is detected.
"""

from .models import (
    AmbiguitySignal,
    AmbiguityType,
    ClarificationPrompt,
    KnowledgeNode,
)


class ClarificationGeneratorImpl:
    """
    Implementation of clarification generation.
    
    Generates structured questions to resolve ambiguity.
    """
    
    def __init__(self, knowledge_store: dict[str, KnowledgeNode]):
        """
        Initialize generator.
        
        Args:
            knowledge_store: Map of node_id -> KnowledgeNode
        """
        self._knowledge_store = knowledge_store
    
    def generate_clarification(
        self, 
        ambiguity: AmbiguitySignal
    ) -> ClarificationPrompt:
        """
        Generate clarifying question for user.
        
        Args:
            ambiguity: Detected ambiguity signal
            
        Returns:
            Structured clarification question
        """
        # Get conflicting facts
        facts = [
            self._knowledge_store.get(fid) 
            for fid in ambiguity.conflicting_facts
        ]
        facts = [f for f in facts if f is not None]
        
        if not facts:
            return ClarificationPrompt(
                question="Unable to determine clarification needed.",
                options=[],
                explanation="No facts available for clarification.",
            )
        
        # Generate based on ambiguity type
        if ambiguity.ambiguity_type == AmbiguityType.TEMPORAL:
            return self._generate_temporal_clarification(facts, ambiguity)
        elif ambiguity.ambiguity_type == AmbiguityType.REFERENTIAL:
            return self._generate_referential_clarification(facts, ambiguity)
        else:
            return self._generate_generic_clarification(facts, ambiguity)
    
    def _generate_temporal_clarification(
        self, 
        facts: list[KnowledgeNode],
        ambiguity: AmbiguitySignal
    ) -> ClarificationPrompt:
        """Generate temporal clarification."""
        options = []
        confidence_impact = {}
        
        for fact in facts:
            time_str = str(fact.start_time.year) if fact.start_time else "unknown"
            option = f"{fact.content} ({time_str})"
            options.append(option)
            confidence_impact[option] = fact.confidence
        
        return ClarificationPrompt(
            question="There are conflicting dates. Which is correct?",
            options=options,
            explanation=ambiguity.description,
            confidence_impact=confidence_impact,
        )
    
    def _generate_referential_clarification(
        self, 
        facts: list[KnowledgeNode],
        ambiguity: AmbiguitySignal
    ) -> ClarificationPrompt:
        """Generate referential clarification."""
        options = [f.content for f in facts]
        confidence_impact = {f.content: f.confidence for f in facts}
        
        return ClarificationPrompt(
            question="Who or what does this refer to?",
            options=options,
            explanation=ambiguity.description,
            confidence_impact=confidence_impact,
        )
    
    def _generate_generic_clarification(
        self, 
        facts: list[KnowledgeNode],
        ambiguity: AmbiguitySignal
    ) -> ClarificationPrompt:
        """Generate generic clarification."""
        options = []
        confidence_impact = {}
        
        for fact in facts:
            source_label = f"Source: {fact.source_type.value}"
            option = f"{fact.content} ({source_label})"
            options.append(option)
            confidence_impact[option] = fact.confidence
        
        return ClarificationPrompt(
            question="There are conflicting claims. Which should I trust?",
            options=options,
            explanation=ambiguity.description,
            confidence_impact=confidence_impact,
        )

"""
Slice 13 — Knowledge Agent Interface

Protocol definitions for dependency injection and testing.

These are FROZEN contracts - implementations may vary,
but interfaces must remain stable.
"""

from typing import Protocol

from .models import (
    AmbiguitySignal,
    ClarificationPrompt,
    ConflictReport,
    Explanation,
    KnowledgeContext,
    KnowledgeQuery,
    KnowledgeResponse,
    MemoryProposal,
    MemoryProposalResult,
    ReasoningTrace,
)


class KnowledgeAgent(Protocol):
    """
    🔒 FROZEN — Primary Knowledge Agent Interface
    
    This is the public API for all knowledge operations.
    
    Authority:
    - Can analyze and reason
    - Can detect conflicts
    - Can propose updates
    - Can ask clarifying questions
    - CANNOT mutate state
    - CANNOT enforce policies
    - CANNOT trigger side effects
    
    Safety Guarantees:
    - Deterministic (same input → same output)
    - Stateless (no hidden state)
    - Explainable (all reasoning traceable)
    - Non-coercive (advisory only)
    """
    
    def answer_query(self, request: KnowledgeQuery) -> KnowledgeResponse:
        """
        Answer user question with reasoning trace.
        
        This method:
        - Traverses knowledge graph
        - Detects conflicts
        - Assigns confidence
        - Generates explanation
        - Surfaces ambiguity
        
        NEVER:
        - Hallucinates without marking uncertainty
        - Hides conflicts
        - Overwrites facts
        - Makes decisions for user
        
        Args:
            request: User question with context
            
        Returns:
            Answer with full reasoning trace
        """
        ...
    
    def detect_conflicts(self, context: KnowledgeContext) -> ConflictReport:
        """
        Detect contradictions in knowledge.
        
        Scans for:
        - Logical conflicts (mutual exclusion)
        - Temporal conflicts (overlapping events)
        - Causal conflicts (cause mismatch)
        - Source conflicts (authority disagreement)
        
        Args:
            context: Scope for conflict detection
            
        Returns:
            Report of all conflicts found
        """
        ...
    
    def propose_memory_update(
        self, 
        proposal: MemoryProposal
    ) -> MemoryProposalResult:
        """
        Propose knowledge update (requires user consent).
        
        This method ONLY proposes. It does NOT:
        - Write to database
        - Mutate state
        - Apply changes
        
        Slice 11 handles actual persistence.
        
        Args:
            proposal: Proposed facts with justification
            
        Returns:
            Whether proposal is accepted
        """
        ...
    
    def generate_clarification(
        self, 
        ambiguity: AmbiguitySignal
    ) -> ClarificationPrompt:
        """
        Generate clarifying question for user.
        
        When system encounters:
        - Multiple interpretations
        - Conflicting facts
        - Underspecified queries
        
        It must ask, not guess.
        
        Args:
            ambiguity: Detected ambiguity signal
            
        Returns:
            Structured clarification question
        """
        ...
    
    def explain_reasoning(self, trace: ReasoningTrace) -> Explanation:
        """
        Explain how conclusion was reached.
        
        Every answer must be explainable:
        - Which sources used
        - Which reasoning steps
        - Which assumptions made
        - Which conflicts encountered
        
        Args:
            trace: Reasoning trace to explain
            
        Returns:
            Human-readable explanation
        """
        ...


class ConflictDetector(Protocol):
    """
    🔒 FROZEN — Conflict Detection Interface
    
    Detects contradictions between knowledge nodes.
    """
    
    def detect(
        self, 
        node_ids: list[str], 
        context: KnowledgeContext
    ) -> ConflictReport:
        """Detect conflicts among nodes."""
        ...


class AmbiguityResolver(Protocol):
    """
    🔒 FROZEN — Ambiguity Resolution Interface
    
    Generates clarifying questions when meaning is unclear.
    """
    
    def generate_clarification(
        self, 
        ambiguity: AmbiguitySignal
    ) -> ClarificationPrompt:
        """Generate clarification question."""
        ...


class ReasoningEngine(Protocol):
    """
    🔒 FROZEN — Reasoning Engine Interface
    
    Traverses knowledge graph and constructs answers.
    """
    
    def reason(
        self, 
        query: KnowledgeQuery, 
        context: KnowledgeContext
    ) -> KnowledgeResponse:
        """Reason over knowledge to answer query."""
        ...


class ExplanationGenerator(Protocol):
    """
    🔒 FROZEN — Explanation Generation Interface
    
    Explains how conclusions were reached.
    """
    
    def explain(self, trace: ReasoningTrace) -> Explanation:
        """Generate explanation from reasoning trace."""
        ...


class SafetyGuard(Protocol):
    """
    🔒 FROZEN — Safety & Ethics Layer
    
    Prevents forbidden inference and unsafe behavior.
    """
    
    def check(self, proposal: MemoryProposal) -> bool:
        """
        Check if proposal violates safety rules.
        
        Rejects:
        - Sensitive trait inference
        - Psychological profiling
        - Behavioral manipulation
        - Medical/legal claims
        
        Returns:
            True if safe, False if blocked
        """
        ...

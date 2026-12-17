"""
Slice 13 — Knowledge Agent Implementation

Main implementation of the Knowledge Agent interface.
"""

from datetime import datetime

from .clarification import ClarificationGeneratorImpl
from .conflict import ConflictDetectorImpl
from .interface import KnowledgeAgent
from .models import (
    AmbiguitySignal,
    ClarificationPrompt,
    ConflictReport,
    Explanation,
    KnowledgeContext,
    KnowledgeNode,
    KnowledgeQuery,
    KnowledgeResponse,
    MemoryProposal,
    MemoryProposalResult,
    ReasoningTrace,
)
from .reasoning import ReasoningEngineImpl
from .safety import get_safety_guard


class KnowledgeAgentImpl:
    """
    Implementation of Knowledge Agent (FROZEN interface).
    
    This is a READ-ONLY, STATELESS, DETERMINISTIC reasoning system.
    
    It CANNOT:
    - Mutate state
    - Write to database
    - Enforce policies
    - Trigger side effects
    
    It CAN:
    - Analyze and reason
    - Detect conflicts
    - Propose updates
    - Ask clarifying questions
    """
    
    def __init__(self):
        """Initialize knowledge agent."""
        # In-memory knowledge store (in production, this would be a database)
        self._knowledge_store: dict[str, KnowledgeNode] = {}
        
        # Components
        self._safety_guard = get_safety_guard()
        self._conflict_detector = ConflictDetectorImpl(self._knowledge_store)
        self._clarification_generator = ClarificationGeneratorImpl(self._knowledge_store)
        self._reasoning_engine = ReasoningEngineImpl(self._knowledge_store)
    
    def answer_query(self, request: KnowledgeQuery) -> KnowledgeResponse:
        """
        Answer user question with reasoning trace.
        
        This is DETERMINISTIC: same input → same output.
        This is STATELESS: no side effects.
        This is EXPLAINABLE: full reasoning trace.
        """
        # Safety check query
        is_safe, reason = self._safety_guard.check_query(request.question)
        if not is_safe:
            # Return refusal with explanation
            return KnowledgeResponse(
                answer=f"I cannot answer that question. {reason}",
                confidence=0.0,
                sources=[],
                reasoning_trace=ReasoningTrace(
                    steps=[],
                    depth=0,
                    model="slice13-v1",
                ),
                unresolved_ambiguities=[],
                explanation=Explanation(
                    narrative=f"Query blocked by safety layer: {reason}",
                    steps=["Safety check failed"],
                    assumptions=[],
                    sources=[],
                ),
            )
        
        # Build context from request
        context = KnowledgeContext(
            transcript_ids=request.context_ids,
            document_ids=[],
            temporal_scope=None,
        )
        
        # Use reasoning engine
        return self._reasoning_engine.reason(request, context)
    
    def detect_conflicts(self, context: KnowledgeContext) -> ConflictReport:
        """
        Detect contradictions in knowledge.
        
        This NEVER hides conflicts.
        This NEVER merges contradictions.
        """
        # Get all node IDs from context
        node_ids = list(self._knowledge_store.keys())
        
        # Use conflict detector
        return self._conflict_detector.detect(node_ids, context)
    
    def propose_memory_update(
        self, 
        proposal: MemoryProposal
    ) -> MemoryProposalResult:
        """
        Propose knowledge update (requires user consent).
        
        This method ONLY proposes.
        It does NOT write to database.
        It does NOT mutate state.
        """
        # Safety check proposal
        is_safe, reason = self._safety_guard.check(proposal)
        
        if not is_safe:
            return MemoryProposalResult(
                accepted=False,
                reason=reason,
            )
        
        # Check confidence threshold
        if proposal.confidence < 0.5:
            return MemoryProposalResult(
                accepted=False,
                reason="Confidence too low for memory update",
            )
        
        # Proposal is valid
        return MemoryProposalResult(
            accepted=True,
            reason=None,
        )
    
    def generate_clarification(
        self, 
        ambiguity: AmbiguitySignal
    ) -> ClarificationPrompt:
        """
        Generate clarifying question for user.
        
        This NEVER guesses on ambiguity.
        This ALWAYS asks when unclear.
        """
        return self._clarification_generator.generate_clarification(ambiguity)
    
    def explain_reasoning(self, trace: ReasoningTrace) -> Explanation:
        """
        Explain how conclusion was reached.
        
        Every answer is EXPLAINABLE.
        Every conclusion is TRACEABLE.
        """
        return Explanation(
            narrative=f"Reasoning completed in {trace.depth} steps using {trace.model}",
            steps=[step.description for step in trace.steps],
            assumptions=["Using highest confidence facts"],
            sources=[],
        )
    
    # ========================================================================
    # Test Helpers (for testing only)
    # ========================================================================
    
    def _add_test_node(self, node: KnowledgeNode) -> None:
        """Add node to store (TEST ONLY - not part of frozen interface)."""
        self._knowledge_store[node.id] = node
    
    def _clear_test_store(self) -> None:
        """Clear store (TEST ONLY - not part of frozen interface)."""
        self._knowledge_store.clear()
    
    def _get_test_store(self) -> dict[str, KnowledgeNode]:
        """Get store (TEST ONLY - not part of frozen interface)."""
        return self._knowledge_store

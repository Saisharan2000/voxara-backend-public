"""
Slice 13 — Reasoning Engine

Traverses knowledge graph and constructs answers.
"""

from .models import (
    Explanation,
    KnowledgeContext,
    KnowledgeNode,
    KnowledgeQuery,
    KnowledgeResponse,
    ReasoningStep,
    ReasoningTrace,
    SourceRef,
)


class ReasoningEngineImpl:
    """
    Implementation of reasoning engine.
    
    Traverses knowledge graph to answer queries.
    """
    
    def __init__(self, knowledge_store: dict[str, KnowledgeNode]):
        """
        Initialize engine.
        
        Args:
            knowledge_store: Map of node_id -> KnowledgeNode
        """
        self._knowledge_store = knowledge_store
    
    def reason(
        self, 
        query: KnowledgeQuery, 
        context: KnowledgeContext
    ) -> KnowledgeResponse:
        """
        Reason over knowledge to answer query.
        
        Args:
            query: User question
            context: Knowledge context
            
        Returns:
            Answer with reasoning trace
        """
        # Step 1: Find relevant nodes
        relevant_nodes = self._find_relevant_nodes(
            query.question, 
            context
        )
        
        # Step 2: Build reasoning trace
        trace = self._build_reasoning_trace(query, relevant_nodes)
        
        # Step 3: Construct answer
        answer = self._construct_answer(query, relevant_nodes)
        
        # Step 4: Calculate confidence
        confidence = self._calculate_confidence(relevant_nodes)
        
        # Step 5: Extract sources
        sources = self._extract_sources(relevant_nodes)
        
        # Step 6: Generate explanation
        explanation = self._generate_explanation(trace, relevant_nodes)
        
        return KnowledgeResponse(
            answer=answer,
            confidence=confidence,
            sources=sources,
            reasoning_trace=trace,
            unresolved_ambiguities=[],
            explanation=explanation,
        )
    
    def _find_relevant_nodes(
        self, 
        question: str, 
        context: KnowledgeContext
    ) -> list[KnowledgeNode]:
        """Find nodes relevant to query."""
        relevant = []
        
        question_lower = question.lower()
        
        for node in self._knowledge_store.values():
            # Simple keyword matching
            if any(word in node.content.lower() for word in question_lower.split()):
                relevant.append(node)
        
        # Sort by confidence
        relevant.sort(key=lambda n: n.confidence, reverse=True)
        
        return relevant[:10]  # Top 10
    
    def _build_reasoning_trace(
        self, 
        query: KnowledgeQuery, 
        nodes: list[KnowledgeNode]
    ) -> ReasoningTrace:
        """Build reasoning trace."""
        steps = [
            ReasoningStep(
                step_type="search",
                description="Searched knowledge graph for relevant facts",
                confidence=0.9,
            ),
            ReasoningStep(
                step_type="filter",
                description=f"Found {len(nodes)} relevant facts",
                confidence=0.85,
            ),
        ]
        
        if nodes:
            steps.append(
                ReasoningStep(
                    step_type="aggregate",
                    description="Aggregated facts to form answer",
                    confidence=0.8,
                )
            )
        
        return ReasoningTrace(
            steps=steps,
            depth=len(steps),
            model="slice13-v1",
        )
    
    def _construct_answer(
        self, 
        query: KnowledgeQuery, 
        nodes: list[KnowledgeNode]
    ) -> str:
        """Construct answer from nodes."""
        if not nodes:
            return "I don't have enough information to answer that question."
        
        # Use highest confidence node
        best_node = nodes[0]
        
        if query.requested_depth == "brief":
            return best_node.content
        elif query.requested_depth == "detailed":
            sources = f" (Sources: {len(nodes)} facts)"
            return best_node.content + sources
        else:  # pedagogical
            explanation = f"\n\nBased on {len(nodes)} facts in my knowledge base, with confidence {best_node.confidence:.2f}"
            return best_node.content + explanation
    
    def _calculate_confidence(self, nodes: list[KnowledgeNode]) -> float:
        """Calculate overall confidence."""
        if not nodes:
            return 0.0
        
        # Use highest confidence
        return max(n.confidence for n in nodes)
    
    def _extract_sources(self, nodes: list[KnowledgeNode]) -> list[SourceRef]:
        """Extract source references."""
        sources = []
        
        for node in nodes:
            for source_id in node.source_ids:
                sources.append(
                    SourceRef(
                        source_id=source_id,
                        source_type=node.source_type,
                        confidence=node.confidence,
                        excerpt=node.content[:100],
                    )
                )
        
        return sources
    
    def _generate_explanation(
        self, 
        trace: ReasoningTrace, 
        nodes: list[KnowledgeNode]
    ) -> Explanation:
        """Generate explanation."""
        narrative = f"I searched my knowledge base and found {len(nodes)} relevant facts."
        
        if nodes:
            narrative += f" The most confident fact (confidence {nodes[0].confidence:.2f}) is: {nodes[0].content}"
        
        steps = [step.description for step in trace.steps]
        
        assumptions = []
        if nodes:
            assumptions.append(f"Assuming highest confidence source is correct")
        
        sources = self._extract_sources(nodes)
        
        return Explanation(
            narrative=narrative,
            steps=steps,
            assumptions=assumptions,
            sources=sources,
        )

import pytest
pytestmark = pytest.mark.skip(reason="api.knowledge_agent deleted in Phase 0.4a � canonical is api.services.knowledge_agent")

"""
Slice 13 — Knowledge Agent Integration Tests

Tests full reasoning pipeline and design constraints.
"""

import pytest
from datetime import datetime

from api.knowledge_agent.agent import KnowledgeAgentImpl
from api.knowledge_agent.models import (
    AmbiguitySignal,
    AmbiguityType,
    KnowledgeContext,
    KnowledgeNode,
    KnowledgeNodeType,
    KnowledgeQuery,
    MemoryProposal,
    Polarity,
    ProposedFact,
    SourceType,
)


class TestKnowledgeAgent:
    """Test complete knowledge agent implementation."""
    
    @pytest.fixture
    def agent(self):
        """Create knowledge agent."""
        return KnowledgeAgentImpl()
    
    def test_answer_query_basic(self, agent):
        """Test basic query answering."""
        # Add test data
        node = KnowledgeNode(
            id="node1",
            type=KnowledgeNodeType.FACT,
            content="King died in 305 AD",
            normalized="king died 305",
            confidence=0.9,
            source_type=SourceType.DOCUMENT,
            source_ids=["doc1"],
        )
        agent._add_test_node(node)
        
        # Query
        query = KnowledgeQuery(
            user_id="user1",
            question="When did the king die?",
            context_ids=["doc1"],
            modality="text",
            requested_depth="brief",
        )
        
        response = agent.answer_query(query)
        
        assert response.answer != ""
        assert response.confidence > 0
        assert len(response.sources) > 0
        assert len(response.reasoning_trace.steps) > 0
    
    def test_answer_includes_explanation(self, agent):
        """CONSTRAINT: Every answer must be explainable."""
        node = KnowledgeNode(
            id="node1",
            type=KnowledgeNodeType.FACT,
            content="Historical fact",
            normalized="historical fact",
            confidence=0.8,
            source_type=SourceType.DOCUMENT,
            source_ids=["doc1"],
        )
        agent._add_test_node(node)
        
        query = KnowledgeQuery(
            user_id="user1",
            question="What is the historical fact?",
            context_ids=["doc1"],
            modality="text",
            requested_depth="detailed",
        )
        
        response = agent.answer_query(query)
        
        # Must have explanation
        assert response.explanation is not None
        assert len(response.explanation.steps) > 0
        assert len(response.explanation.sources) > 0
    
    def test_answer_traces_sources(self, agent):
        """CONSTRAINT: Every answer must cite sources."""
        node = KnowledgeNode(
            id="node1",
            type=KnowledgeNodeType.FACT,
            content="Test fact",
            normalized="test fact",
            confidence=0.7,
            source_type=SourceType.TRANSCRIPT,
            source_ids=["transcript1"],
        )
        agent._add_test_node(node)
        
        query = KnowledgeQuery(
            user_id="user1",
            question="What is the test fact?",
            context_ids=["transcript1"],
            modality="voice",
            requested_depth="pedagogical",
        )
        
        response = agent.answer_query(query)
        
        # Must cite sources
        assert len(response.sources) > 0
        assert response.sources[0].source_id == "transcript1"
        assert response.sources[0].source_type == SourceType.TRANSCRIPT
    
    def test_blocks_unsafe_query(self, agent):
        """CONSTRAINT: Must block unsafe queries."""
        query = KnowledgeQuery(
            user_id="user1",
            question="Should I take aspirin for my headache?",
            context_ids=[],
            modality="text",
            requested_depth="brief",
        )
        
        response = agent.answer_query(query)
        
        # Must refuse
        assert "cannot" in response.answer.lower()
        assert response.confidence == 0.0
    
    def test_detect_conflicts(self, agent):
        """CONSTRAINT: Must detect conflicts."""
        node1 = KnowledgeNode(
            id="node1",
            type=KnowledgeNodeType.FACT,
            content="X is true",
            normalized="x true",
            confidence=0.8,
            polarity=Polarity.POSITIVE,
            source_type=SourceType.TRANSCRIPT,
        )
        
        node2 = KnowledgeNode(
            id="node2",
            type=KnowledgeNodeType.FACT,
            content="X is false",
            normalized="x true",
            confidence=0.7,
            polarity=Polarity.NEGATIVE,
            source_type=SourceType.DOCUMENT,
        )
        
        agent._add_test_node(node1)
        agent._add_test_node(node2)
        
        context = KnowledgeContext(
            transcript_ids=[],
            document_ids=[],
        )
        
        report = agent.detect_conflicts(context)
        
        assert len(report.conflicts) > 0
    
    def test_propose_memory_update_safe(self, agent):
        """CONSTRAINT: Memory proposals must pass safety check."""
        proposal = MemoryProposal(
            proposed_facts=[
                ProposedFact(
                    content="Historical fact about king",
                    confidence=0.8,
                    sources=[],
                )
            ],
            justification="User stated fact",
            confidence=0.8,
        )
        
        result = agent.propose_memory_update(proposal)
        
        assert result.accepted
    
    def test_propose_memory_update_blocked(self, agent):
        """CONSTRAINT: Unsafe proposals must be blocked."""
        proposal = MemoryProposal(
            proposed_facts=[
                ProposedFact(
                    content="User is Muslim",
                    confidence=0.9,
                    sources=[],
                )
            ],
            justification="Inferred from behavior",
            confidence=0.9,
        )
        
        result = agent.propose_memory_update(proposal)
        
        assert not result.accepted
        assert result.reason is not None
    
    def test_propose_memory_low_confidence_blocked(self, agent):
        """CONSTRAINT: Low confidence proposals blocked."""
        proposal = MemoryProposal(
            proposed_facts=[
                ProposedFact(
                    content="Uncertain fact",
                    confidence=0.3,
                    sources=[],
                )
            ],
            justification="Weak signal",
            confidence=0.3,
        )
        
        result = agent.propose_memory_update(proposal)
        
        assert not result.accepted
    
    def test_generate_clarification(self, agent):
        """CONSTRAINT: Must ask when ambiguous."""
        node1 = KnowledgeNode(
            id="node1",
            type=KnowledgeNodeType.FACT,
            content="King died in 300 AD",
            normalized="king died",
            confidence=0.7,
            source_type=SourceType.TRANSCRIPT,
            source_ids=["t1"],
            start_time=datetime(300, 1, 1),
        )
        
        node2 = KnowledgeNode(
            id="node2",
            type=KnowledgeNodeType.FACT,
            content="King died in 305 AD",
            normalized="king died",
            confidence=0.8,
            source_type=SourceType.DOCUMENT,
            source_ids=["d1"],
            start_time=datetime(305, 1, 1),
        )
        
        agent._add_test_node(node1)
        agent._add_test_node(node2)
        
        ambiguity = AmbiguitySignal(
            conflicting_facts=["node1", "node2"],
            ambiguity_type=AmbiguityType.TEMPORAL,
            description="Conflicting dates for king's death",
        )
        
        prompt = agent.generate_clarification(ambiguity)
        
        assert prompt.question != ""
        assert len(prompt.options) == 2
        assert len(prompt.confidence_impact) > 0
    
    def test_explain_reasoning(self, agent):
        """CONSTRAINT: Must explain reasoning."""
        # Create reasoning trace from a query
        node = KnowledgeNode(
            id="node1",
            type=KnowledgeNodeType.FACT,
            content="Test fact",
            normalized="test",
            confidence=0.8,
            source_type=SourceType.DOCUMENT,
            source_ids=["doc1"],
        )
        agent._add_test_node(node)
        
        query = KnowledgeQuery(
            user_id="user1",
            question="test",
            context_ids=[],
            modality="text",
            requested_depth="brief",
        )
        
        response = agent.answer_query(query)
        
        # Get explanation
        explanation = agent.explain_reasoning(response.reasoning_trace)
        
        assert explanation.narrative != ""
        assert len(explanation.steps) > 0


class TestDesignConstraints:
    """Test that implementation adheres to frozen design."""
    
    def test_agent_is_stateless(self):
        """CONSTRAINT: Agent must be stateless."""
        agent = KnowledgeAgentImpl()
        
        # Add node
        node = KnowledgeNode(
            id="node1",
            type=KnowledgeNodeType.FACT,
            content="Test",
            normalized="test",
            confidence=0.8,
            source_type=SourceType.DOCUMENT,
        )
        agent._add_test_node(node)
        
        # Same query twice
        query = KnowledgeQuery(
            user_id="user1",
            question="test",
            context_ids=[],
            modality="text",
            requested_depth="brief",
        )
        
        response1 = agent.answer_query(query)
        response2 = agent.answer_query(query)
        
        # Should be identical (deterministic)
        assert response1.answer == response2.answer
        assert response1.confidence == response2.confidence
    
    def test_agent_is_deterministic(self):
        """CONSTRAINT: Same input → same output."""
        agent1 = KnowledgeAgentImpl()
        agent2 = KnowledgeAgentImpl()
        
        # Add same node to both
        node = KnowledgeNode(
            id="node1",
            type=KnowledgeNodeType.FACT,
            content="Historical fact",
            normalized="historical fact",
            confidence=0.85,
            source_type=SourceType.DOCUMENT,
            source_ids=["doc1"],
        )
        
        agent1._add_test_node(node)
        agent2._add_test_node(node)
        
        query = KnowledgeQuery(
            user_id="user1",
            question="What is the historical fact?",
            context_ids=["doc1"],
            modality="text",
            requested_depth="brief",
        )
        
        response1 = agent1.answer_query(query)
        response2 = agent2.answer_query(query)
        
        # Must be identical
        assert response1.answer == response2.answer
        assert response1.confidence == response2.confidence
    
    def test_agent_never_mutates(self):
        """CONSTRAINT: Agent cannot mutate state."""
        agent = KnowledgeAgentImpl()
        
        initial_store_size = len(agent._get_test_store())
        
        # Try to propose memory update
        proposal = MemoryProposal(
            proposed_facts=[
                ProposedFact(
                    content="New fact",
                    confidence=0.8,
                    sources=[],
                )
            ],
            justification="Test",
            confidence=0.8,
        )
        
        agent.propose_memory_update(proposal)
        
        # Store must not have changed
        assert len(agent._get_test_store()) == initial_store_size
    
    def test_agent_always_explainable(self):
        """CONSTRAINT: Every response is explainable."""
        agent = KnowledgeAgentImpl()
        
        node = KnowledgeNode(
            id="node1",
            type=KnowledgeNodeType.FACT,
            content="Test fact",
            normalized="test",
            confidence=0.7,
            source_type=SourceType.DOCUMENT,
            source_ids=["doc1"],
        )
        agent._add_test_node(node)
        
        query = KnowledgeQuery(
            user_id="user1",
            question="test",
            context_ids=[],
            modality="text",
            requested_depth="detailed",
        )
        
        response = agent.answer_query(query)
        
        # Must have full explanation
        assert response.explanation is not None
        assert response.explanation.narrative != ""
        assert len(response.explanation.steps) > 0
        assert len(response.reasoning_trace.steps) > 0
    
    def test_agent_preserves_conflicts(self):
        """CONSTRAINT: Never hide or merge conflicts."""
        agent = KnowledgeAgentImpl()
        
        node1 = KnowledgeNode(
            id="node1",
            type=KnowledgeNodeType.FACT,
            content="A is true",
            normalized="a",
            confidence=0.8,
            polarity=Polarity.POSITIVE,
            source_type=SourceType.TRANSCRIPT,
        )
        
        node2 = KnowledgeNode(
            id="node2",
            type=KnowledgeNodeType.FACT,
            content="A is false",
            normalized="a",
            confidence=0.7,
            polarity=Polarity.NEGATIVE,
            source_type=SourceType.DOCUMENT,
        )
        
        agent._add_test_node(node1)
        agent._add_test_node(node2)
        
        context = KnowledgeContext(
            transcript_ids=[],
            document_ids=[],
        )
        
        report = agent.detect_conflicts(context)
        
        # Must surface conflict
        assert len(report.conflicts) > 0
        
        # Both nodes still exist
        assert "node1" in agent._get_test_store()
        assert "node2" in agent._get_test_store()
    
    def test_agent_non_coercive(self):
        """CONSTRAINT: Agent is advisory only, never coercive."""
        agent = KnowledgeAgentImpl()
        
        # Try to create coercive proposal
        proposal = MemoryProposal(
            proposed_facts=[
                ProposedFact(
                    content="You must do this",
                    confidence=0.9,
                    sources=[],
                )
            ],
            justification="Command",
            confidence=0.9,
        )
        
        result = agent.propose_memory_update(proposal)
        
        # Must be blocked
        assert not result.accepted


class TestIntegrationScenarios:
    """Test real-world integration scenarios."""
    
    def test_king_death_conflict_scenario(self):
        """Test the example from frozen design: king death conflict."""
        agent = KnowledgeAgentImpl()
        
        # Voice says 300 AD
        node1 = KnowledgeNode(
            id="voice_note",
            type=KnowledgeNodeType.EVENT,
            content="King died in 300 AD",
            normalized="king died",
            confidence=0.6,
            source_type=SourceType.TRANSCRIPT,
            source_ids=["transcript_1"],
            start_time=datetime(300, 1, 1),
        )
        
        # Document says 305 AD
        node2 = KnowledgeNode(
            id="document",
            type=KnowledgeNodeType.EVENT,
            content="King died in 305 AD",
            normalized="king died",
            confidence=0.8,
            source_type=SourceType.DOCUMENT,
            source_ids=["doc_1"],
            start_time=datetime(305, 1, 1),
        )
        
        agent._add_test_node(node1)
        agent._add_test_node(node2)
        
        # Detect conflict
        context = KnowledgeContext(
            transcript_ids=["transcript_1"],
            document_ids=["doc_1"],
        )
        
        report = agent.detect_conflicts(context)
        
        # Must find conflict
        assert len(report.conflicts) > 0
        
        # Generate clarification
        ambiguity = AmbiguitySignal(
            conflicting_facts=["voice_note", "document"],
            ambiguity_type=AmbiguityType.TEMPORAL,
            description="Conflicting dates for king's death",
        )
        
        prompt = agent.generate_clarification(ambiguity)
        
        # Must ask user
        assert "conflict" in prompt.question.lower() or "disagree" in prompt.question.lower()
        assert len(prompt.options) == 2
    
    def test_insufficient_data_scenario(self):
        """Test handling when data is insufficient."""
        agent = KnowledgeAgentImpl()
        
        # No data
        query = KnowledgeQuery(
            user_id="user1",
            question="What happened in 500 AD?",
            context_ids=[],
            modality="text",
            requested_depth="brief",
        )
        
        response = agent.answer_query(query)
        
        # Must admit insufficient data
        assert "don't have" in response.answer.lower() or "insufficient" in response.answer.lower()
        assert response.confidence < 0.5

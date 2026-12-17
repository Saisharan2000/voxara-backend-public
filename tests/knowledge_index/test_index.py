import pytest
pytestmark = pytest.mark.skip(reason="api.knowledge_index deleted in Phase 0.4b � canonical is api.services.knowledge_agent")

"""
Slice 14 — Tests (Knowledge Index)

Tests for knowledge indexing and retrieval.
"""

import pytest
from datetime import datetime

from api.knowledge_index.models import (
    KnowledgeChunk,
    SourceRef,
    RetrievalRequest,
    ClaimType,
    Modality,
    Polarity,
    SourceType,
    TimeRange,
)
from api.knowledge_index.retrieval import (
    InMemoryChunkStore,
    BasicRetrievalEngine,
)
from api.knowledge_index.index import KnowledgeIndexImpl


class TestKnowledgeChunkModels:
    """Test frozen data models."""
    
    def test_knowledge_chunk_creation(self):
        """Test creating a knowledge chunk."""
        source = SourceRef(
            source_id="doc1",
            source_type=SourceType.DOCUMENT,
            source_uri="file://test.txt",
        )
        
        chunk = KnowledgeChunk(
            chunk_id="chunk1",
            content="King X died in 300 AD",
            claim_type=ClaimType.FACT,
            modality=Modality.ASSERTED,
            polarity=Polarity.POSITIVE,
            source_ref=source,
            confidence=0.8,
        )
        
        assert chunk.chunk_id == "chunk1"
        assert chunk.content == "King X died in 300 AD"
        assert chunk.confidence == 0.8
        assert chunk.claim_type == ClaimType.FACT
    
    def test_chunk_immutability(self):
        """Test that chunks are immutable."""
        source = SourceRef(
            source_id="doc1",
            source_type=SourceType.DOCUMENT,
            source_uri="file://test.txt",
        )
        
        chunk = KnowledgeChunk(
            chunk_id="chunk1",
            content="Test",
            claim_type=ClaimType.FACT,
            modality=Modality.ASSERTED,
            polarity=Polarity.POSITIVE,
            source_ref=source,
            confidence=0.8,
        )
        
        # Should raise error when trying to mutate
        with pytest.raises(AttributeError):
            chunk.content = "Modified"  # type: ignore
    
    def test_confidence_bounds(self):
        """Test confidence must be in [0.0, 1.0] and never 1.0."""
        source = SourceRef(
            source_id="doc1",
            source_type=SourceType.DOCUMENT,
            source_uri="file://test.txt",
        )
        
        # Valid confidence
        chunk = KnowledgeChunk(
            chunk_id="chunk1",
            content="Test",
            claim_type=ClaimType.FACT,
            modality=Modality.ASSERTED,
            polarity=Polarity.POSITIVE,
            source_ref=source,
            confidence=0.8,
        )
        assert chunk.confidence == 0.8
        
        # Invalid: confidence = 1.0 (absolute certainty forbidden)
        with pytest.raises(ValueError, match="cannot be 1.0"):
            KnowledgeChunk(
                chunk_id="chunk2",
                content="Test",
                claim_type=ClaimType.FACT,
                modality=Modality.ASSERTED,
                polarity=Polarity.POSITIVE,
                source_ref=source,
                confidence=1.0,
            )
        
        # Invalid: confidence > 1.0
        with pytest.raises(ValueError, match="must be in"):
            KnowledgeChunk(
                chunk_id="chunk3",
                content="Test",
                claim_type=ClaimType.FACT,
                modality=Modality.ASSERTED,
                polarity=Polarity.POSITIVE,
                source_ref=source,
                confidence=1.5,
            )


class TestInMemoryChunkStore:
    """Test in-memory chunk storage."""
    
    def test_add_and_retrieve_chunk(self):
        """Test adding and retrieving chunks."""
        store = InMemoryChunkStore()
        
        source = SourceRef(
            source_id="doc1",
            source_type=SourceType.DOCUMENT,
            source_uri="file://test.txt",
        )
        
        chunk = KnowledgeChunk(
            chunk_id="chunk1",
            content="Test content",
            claim_type=ClaimType.FACT,
            modality=Modality.ASSERTED,
            polarity=Polarity.POSITIVE,
            source_ref=source,
            confidence=0.8,
        )
        
        store.add_chunk(chunk)
        
        retrieved = store.get_chunk("chunk1")
        assert retrieved is not None
        assert retrieved.chunk_id == "chunk1"
        assert retrieved.content == "Test content"
    
    def test_get_nonexistent_chunk(self):
        """Test retrieving non-existent chunk returns None."""
        store = InMemoryChunkStore()
        
        result = store.get_chunk("nonexistent")
        assert result is None
    
    def test_list_all_chunks(self):
        """Test listing all chunks."""
        store = InMemoryChunkStore()
        
        source = SourceRef(
            source_id="doc1",
            source_type=SourceType.DOCUMENT,
            source_uri="file://test.txt",
        )
        
        chunk1 = KnowledgeChunk(
            chunk_id="chunk1",
            content="Content 1",
            claim_type=ClaimType.FACT,
            modality=Modality.ASSERTED,
            polarity=Polarity.POSITIVE,
            source_ref=source,
            confidence=0.8,
        )
        
        chunk2 = KnowledgeChunk(
            chunk_id="chunk2",
            content="Content 2",
            claim_type=ClaimType.FACT,
            modality=Modality.ASSERTED,
            polarity=Polarity.POSITIVE,
            source_ref=source,
            confidence=0.7,
        )
        
        store.add_chunk(chunk1)
        store.add_chunk(chunk2)
        
        all_chunks = store.list_all_chunks()
        assert len(all_chunks) == 2
        assert chunk1 in all_chunks
        assert chunk2 in all_chunks


class TestBasicRetrievalEngine:
    """Test basic retrieval engine."""
    
    def test_simple_keyword_retrieval(self):
        """Test simple keyword-based retrieval."""
        store = InMemoryChunkStore()
        engine = BasicRetrievalEngine(store)
        
        source = SourceRef(
            source_id="doc1",
            source_type=SourceType.DOCUMENT,
            source_uri="file://test.txt",
        )
        
        chunk1 = KnowledgeChunk(
            chunk_id="chunk1",
            content="King X died in 300 AD",
            claim_type=ClaimType.FACT,
            modality=Modality.ASSERTED,
            polarity=Polarity.POSITIVE,
            source_ref=source,
            confidence=0.8,
        )
        
        chunk2 = KnowledgeChunk(
            chunk_id="chunk2",
            content="Queen Y was born in 250 AD",
            claim_type=ClaimType.FACT,
            modality=Modality.ASSERTED,
            polarity=Polarity.POSITIVE,
            source_ref=source,
            confidence=0.7,
        )
        
        store.add_chunk(chunk1)
        store.add_chunk(chunk2)
        
        # Query for "King died"
        request = RetrievalRequest(
            query_text="King died",
            top_k=5,
        )
        
        result = engine.retrieve(request)
        
        # Should find chunk1 with higher relevance
        assert len(result.candidate_set.candidates) >= 1
        assert result.candidate_set.candidates[0].chunk.chunk_id == "chunk1"
    
    def test_empty_results(self):
        """Test retrieval with no matches."""
        store = InMemoryChunkStore()
        engine = BasicRetrievalEngine(store)
        
        request = RetrievalRequest(
            query_text="nonexistent query",
            top_k=5,
        )
        
        result = engine.retrieve(request)
        
        assert len(result.candidate_set.candidates) == 0
        assert result.candidate_set.completeness_score == 0.0
    
    def test_top_k_limiting(self):
        """Test that results are limited to top_k."""
        store = InMemoryChunkStore()
        engine = BasicRetrievalEngine(store)
        
        source = SourceRef(
            source_id="doc1",
            source_type=SourceType.DOCUMENT,
            source_uri="file://test.txt",
        )
        
        # Add 10 chunks with "test" keyword
        for i in range(10):
            chunk = KnowledgeChunk(
                chunk_id=f"chunk{i}",
                content=f"Test content {i}",
                claim_type=ClaimType.FACT,
                modality=Modality.ASSERTED,
                polarity=Polarity.POSITIVE,
                source_ref=source,
                confidence=0.8,
            )
            store.add_chunk(chunk)
        
        # Request only top 3
        request = RetrievalRequest(
            query_text="test",
            top_k=3,
        )
        
        result = engine.retrieve(request)
        
        assert len(result.candidate_set.candidates) == 3


class TestKnowledgeIndexImpl:
    """Test main knowledge index implementation."""
    
    def test_query_integration(self):
        """Test end-to-end query through KnowledgeIndexImpl."""
        store = InMemoryChunkStore()
        engine = BasicRetrievalEngine(store)
        index = KnowledgeIndexImpl(store, engine)
        
        source = SourceRef(
            source_id="doc1",
            source_type=SourceType.DOCUMENT,
            source_uri="file://test.txt",
        )
        
        chunk = KnowledgeChunk(
            chunk_id="chunk1",
            content="King X died in 300 AD",
            claim_type=ClaimType.FACT,
            modality=Modality.ASSERTED,
            polarity=Polarity.POSITIVE,
            source_ref=source,
            confidence=0.9,
        )
        
        index._add_test_chunk(chunk)
        
        request = RetrievalRequest(
            query_text="King died",
            top_k=5,
        )
        
        result = index.query(request)
        
        assert len(result.candidate_set.candidates) >= 1
        assert result.candidate_set.candidates[0].chunk.chunk_id == "chunk1"
        assert result.candidate_set.query_trace.query_text == "King died"
    
    def test_get_chunk_by_id(self):
        """Test retrieving chunk by ID."""
        store = InMemoryChunkStore()
        engine = BasicRetrievalEngine(store)
        index = KnowledgeIndexImpl(store, engine)
        
        source = SourceRef(
            source_id="doc1",
            source_type=SourceType.DOCUMENT,
            source_uri="file://test.txt",
        )
        
        chunk = KnowledgeChunk(
            chunk_id="chunk1",
            content="Test",
            claim_type=ClaimType.FACT,
            modality=Modality.ASSERTED,
            polarity=Polarity.POSITIVE,
            source_ref=source,
            confidence=0.8,
        )
        
        index._add_test_chunk(chunk)
        
        retrieved = index.get_chunk("chunk1")
        assert retrieved is not None
        assert retrieved.chunk_id == "chunk1"
    
    def test_propose_memory_update(self):
        """Test memory update proposal (validation only)."""
        store = InMemoryChunkStore()
        engine = BasicRetrievalEngine(store)
        index = KnowledgeIndexImpl(store, engine)
        
        from api.knowledge_index.models import MemoryProposal
        
        proposal = MemoryProposal(
            proposal_id="prop1",
            proposal_type="add",
            reason="Test proposal",
        )
        
        result = index.propose_memory_update(proposal)
        
        # Should validate but not execute
        assert result["proposal_id"] == "prop1"
        assert result["status"] == "pending_approval"
        assert result["valid"] is True


class TestDesignConstraints:
    """Verify frozen design constraints."""
    
    def test_never_return_confidence_1_0(self):
        """Test that confidence=1.0 is forbidden."""
        source = SourceRef(
            source_id="doc1",
            source_type=SourceType.DOCUMENT,
            source_uri="file://test.txt",
        )
        
        with pytest.raises(ValueError, match="cannot be 1.0"):
            KnowledgeChunk(
                chunk_id="chunk1",
                content="Test",
                claim_type=ClaimType.FACT,
                modality=Modality.ASSERTED,
                polarity=Polarity.POSITIVE,
                source_ref=source,
                confidence=1.0,  # Forbidden
            )
    
    def test_deterministic_retrieval(self):
        """Test that retrieval is deterministic (same input → same output)."""
        store = InMemoryChunkStore()
        engine = BasicRetrievalEngine(store)
        
        source = SourceRef(
            source_id="doc1",
            source_type=SourceType.DOCUMENT,
            source_uri="file://test.txt",
        )
        
        # Add test data
        for i in range(5):
            chunk = KnowledgeChunk(
                chunk_id=f"chunk{i}",
                content=f"Test content about topic {i}",
                claim_type=ClaimType.FACT,
                modality=Modality.ASSERTED,
                polarity=Polarity.POSITIVE,
                source_ref=source,
                confidence=0.8,
            )
            store.add_chunk(chunk)
        
        request = RetrievalRequest(
            query_text="topic",
            top_k=3,
        )
        
        # Run same query 5 times
        results = [engine.retrieve(request) for _ in range(5)]
        
        # All results must be identical
        first_result = results[0]
        for result in results[1:]:
            assert len(result.candidate_set.candidates) == len(first_result.candidate_set.candidates)
            for i, candidate in enumerate(result.candidate_set.candidates):
                assert candidate.chunk.chunk_id == first_result.candidate_set.candidates[i].chunk.chunk_id
                assert candidate.relevance_score == first_result.candidate_set.candidates[i].relevance_score
    
    def test_no_mutation_during_operations(self):
        """Test that retrieval operations never mutate stored chunks."""
        store = InMemoryChunkStore()
        engine = BasicRetrievalEngine(store)
        
        source = SourceRef(
            source_id="doc1",
            source_type=SourceType.DOCUMENT,
            source_uri="file://test.txt",
        )
        
        original_chunk = KnowledgeChunk(
            chunk_id="chunk1",
            content="Original content",
            claim_type=ClaimType.FACT,
            modality=Modality.ASSERTED,
            polarity=Polarity.POSITIVE,
            source_ref=source,
            confidence=0.8,
        )
        
        store.add_chunk(original_chunk)
        
        # Capture original state
        original_content = original_chunk.content
        original_confidence = original_chunk.confidence
        
        # Run multiple queries
        request = RetrievalRequest(
            query_text="content",
            top_k=5,
        )
        
        for _ in range(10):
            result = engine.retrieve(request)
            # Access retrieved chunks
            if result.candidate_set.candidates:
                _ = result.candidate_set.candidates[0].chunk.content
        
        # Verify chunk was never mutated
        retrieved = store.get_chunk("chunk1")
        assert retrieved is not None
        assert retrieved.content == original_content
        assert retrieved.confidence == original_confidence
        assert retrieved is original_chunk  # Same object reference
    
    def test_no_write_operations_in_retrieval(self):
        """Test that retrieval never writes to external systems."""
        store = InMemoryChunkStore()
        engine = BasicRetrievalEngine(store)
        
        source = SourceRef(
            source_id="doc1",
            source_type=SourceType.DOCUMENT,
            source_uri="file://test.txt",
        )
        
        chunk = KnowledgeChunk(
            chunk_id="chunk1",
            content="Test",
            claim_type=ClaimType.FACT,
            modality=Modality.ASSERTED,
            polarity=Polarity.POSITIVE,
            source_ref=source,
            confidence=0.8,
        )
        
        store.add_chunk(chunk)
        
        # Count chunks before retrieval
        chunks_before = len(store.list_all_chunks())
        
        # Run retrieval
        request = RetrievalRequest(
            query_text="test",
            top_k=5,
        )
        engine.retrieve(request)
        
        # Count chunks after retrieval
        chunks_after = len(store.list_all_chunks())
        
        # No new chunks should be created
        assert chunks_before == chunks_after
        
        # Verify no side effects on store
        assert len(store.list_all_chunks()) == 1
        assert store.get_chunk("chunk1") is not None
    
    def test_chunks_are_immutable(self):
        """Test that chunks cannot be mutated."""
        source = SourceRef(
            source_id="doc1",
            source_type=SourceType.DOCUMENT,
            source_uri="file://test.txt",
        )
        
        chunk = KnowledgeChunk(
            chunk_id="chunk1",
            content="Original",
            claim_type=ClaimType.FACT,
            modality=Modality.ASSERTED,
            polarity=Polarity.POSITIVE,
            source_ref=source,
            confidence=0.8,
        )
        
        # Mutation should fail
        with pytest.raises(AttributeError):
            chunk.content = "Modified"  # type: ignore
    
    def test_provenance_always_required(self):
        """Test that provenance is always required."""
        # This is enforced by the dataclass - source_ref is required
        # Trying to create without it will fail
        with pytest.raises(TypeError):
            KnowledgeChunk(  # type: ignore
                chunk_id="chunk1",
                content="Test",
                claim_type=ClaimType.FACT,
                modality=Modality.ASSERTED,
                polarity=Polarity.POSITIVE,
                confidence=0.8,
                # Missing source_ref - should fail
            )
    
    def test_retrieval_returns_candidate_set(self):
        """Test that retrieval never returns single answer."""
        store = InMemoryChunkStore()
        engine = BasicRetrievalEngine(store)
        
        request = RetrievalRequest(
            query_text="test",
            top_k=5,
        )
        
        result = engine.retrieve(request)
        
        # Must return CandidateSet (even if empty)
        assert hasattr(result, 'candidate_set')
        assert hasattr(result.candidate_set, 'candidates')
        assert hasattr(result.candidate_set, 'conflicts')
        assert hasattr(result.candidate_set, 'ambiguities')
        assert isinstance(result.candidate_set.candidates, list)

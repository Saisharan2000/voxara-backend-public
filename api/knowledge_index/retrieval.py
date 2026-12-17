"""
Slice 14 — Basic Retrieval Engine Implementation

Simple in-memory implementation for V1.
"""

from datetime import datetime

from .models import (
    KnowledgeChunk,
    Candidate,
    CandidateSet,
    ConflictGroup,
    AmbiguityGroup,
    RetrievalRequest,
    RetrievalResult,
    QueryTrace,
    MatchType,
)
from .interface import ChunkStore, RetrievalEngine


class InMemoryChunkStore:
    """
    Simple in-memory chunk storage.
    
    For testing and V1 implementation.
    Production would use a real database.
    """
    
    def __init__(self):
        self._chunks: dict[str, KnowledgeChunk] = {}
    
    def get_chunk(self, chunk_id: str) -> KnowledgeChunk | None:
        """Retrieve chunk by ID."""
        return self._chunks.get(chunk_id)
    
    def get_chunks(self, chunk_ids: list[str]) -> list[KnowledgeChunk]:
        """Retrieve multiple chunks by ID."""
        return [
            self._chunks[cid]
            for cid in chunk_ids
            if cid in self._chunks
        ]
    
    def list_all_chunks(self) -> list[KnowledgeChunk]:
        """List all chunks."""
        return list(self._chunks.values())
    
    def add_chunk(self, chunk: KnowledgeChunk) -> None:
        """Add chunk to store (for testing)."""
        self._chunks[chunk.chunk_id] = chunk
    
    def clear(self) -> None:
        """Clear all chunks (for testing)."""
        self._chunks.clear()


class BasicRetrievalEngine:
    """
    Basic retrieval engine with symbolic + semantic stages.
    
    Implements the 8-stage retrieval flow:
    1. Symbolic pass (deterministic)
    2. Temporal filtering
    3. Constraint filtering
    4. Conflict expansion (placeholder for now)
    5. Ambiguity expansion (placeholder for now)
    6. Semantic fallback (placeholder for now)
    7. Ranking (relevance-based)
    8. CandidateSet assembly
    
    This is a V1 implementation. Full multi-index architecture
    will be built incrementally.
    """
    
    def __init__(self, chunk_store: ChunkStore):
        self._store = chunk_store
    
    def retrieve(self, request: RetrievalRequest) -> RetrievalResult:
        """
        Execute retrieval query.
        
        Returns CandidateSet with candidates, conflicts, ambiguities.
        """
        start_time = datetime.now()
        stages_executed = []
        
        # Stage 1: Symbolic pass
        candidates = self._symbolic_pass(request)
        stages_executed.append("symbolic_pass")
        symbolic_hits = len(candidates)
        
        # Stage 2: Temporal filtering (if constraints provided)
        if request.temporal_constraints:
            candidates = self._temporal_filter(candidates, request.temporal_constraints)
            stages_executed.append("temporal_filtering")
        
        # Stage 3: Constraint filtering
        if request.claim_type_filter:
            candidates = [
                c for c in candidates
                if c.chunk.claim_type in request.claim_type_filter
            ]
            stages_executed.append("claim_type_filtering")
        
        # Stage 4: Conflict expansion (TODO: integrate with conflict detector)
        conflicts: list[ConflictGroup] = []
        stages_executed.append("conflict_expansion")
        
        # Stage 5: Ambiguity expansion (TODO: integrate with ambiguity resolver)
        ambiguities: list[AmbiguityGroup] = []
        stages_executed.append("ambiguity_expansion")
        
        # Stage 6: Semantic fallback (TODO: add vector search)
        semantic_hits = 0
        stages_executed.append("semantic_fallback")
        
        # Stage 7: Ranking
        candidates = self._rank_candidates(candidates, request.query_text)
        stages_executed.append("ranking")
        
        # Limit to top_k
        candidates = candidates[:request.top_k]
        
        # Stage 8: CandidateSet assembly
        end_time = datetime.now()
        execution_time_ms = (end_time - start_time).total_seconds() * 1000
        
        query_trace = QueryTrace(
            query_text=request.query_text,
            stages_executed=stages_executed,
            symbolic_hits=symbolic_hits,
            semantic_hits=semantic_hits,
            conflict_expansions=len(conflicts),
            ambiguity_detections=len(ambiguities),
            execution_time_ms=execution_time_ms,
        )
        
        candidate_set = CandidateSet(
            candidates=candidates,
            conflicts=conflicts,
            ambiguities=ambiguities,
            query_trace=query_trace,
            retrieval_time=end_time,
            completeness_score=self._compute_completeness(candidates),
        )
        
        return RetrievalResult(
            candidate_set=candidate_set,
            diagnostics={
                "total_chunks_searched": len(self._store.list_all_chunks()),
                "stages_executed": stages_executed,
            },
            warnings=[],
            completeness_score=candidate_set.completeness_score,
            created_at=end_time,
        )
    
    def _symbolic_pass(self, request: RetrievalRequest) -> list[Candidate]:
        """
        Stage 1: Symbolic (deterministic) retrieval.
        
        Simple keyword matching for V1.
        Future: Multi-index architecture with entity, tag, relation indexes.
        """
        query_lower = request.query_text.lower()
        all_chunks = self._store.list_all_chunks()
        
        candidates = []
        for chunk in all_chunks:
            # Simple keyword matching
            content_lower = chunk.content.lower()
            
            # Check if any query words appear in content
            query_words = query_lower.split()
            matches = sum(1 for word in query_words if word in content_lower)
            
            if matches > 0:
                relevance = matches / len(query_words) if query_words else 0.0
                
                candidate = Candidate(
                    chunk=chunk,
                    relevance_score=relevance,
                    match_type=MatchType.SYMBOLIC,
                    provenance_chain=[chunk.source_ref],
                )
                candidates.append(candidate)
        
        return candidates
    
    def _temporal_filter(
        self,
        candidates: list[Candidate],
        time_range
    ) -> list[Candidate]:
        """
        Stage 2: Temporal filtering.
        
        Filter candidates by time constraints.
        """
        filtered = []
        for candidate in candidates:
            chunk = candidate.chunk
            if not chunk.temporal_scope:
                continue
            
            # Check if chunk's temporal scope overlaps with query time range
            if self._time_ranges_overlap(chunk.temporal_scope, time_range):
                filtered.append(candidate)
        
        return filtered
    
    def _time_ranges_overlap(self, range1, range2) -> bool:
        """Check if two time ranges overlap."""
        # Simplified for V1 - assumes both ranges have start/end
        if not range1 or not range2:
            return True  # If either missing, allow
        
        if not range1.start or not range1.end:
            return True
        if not range2.start or not range2.end:
            return True
        
        # Ranges overlap if: start1 <= end2 AND start2 <= end1
        return range1.start <= range2.end and range2.start <= range1.end
    
    def _rank_candidates(
        self,
        candidates: list[Candidate],
        query_text: str
    ) -> list[Candidate]:
        """
        Stage 7: Ranking (not truth).
        
        Rank by:
        - Relevance score
        - Chunk confidence
        - Source trust level
        
        NOT by truth value.
        """
        def rank_score(candidate: Candidate) -> float:
            # Weighted combination
            relevance = candidate.relevance_score
            confidence = candidate.chunk.confidence
            trust = candidate.chunk.source_ref.trust_level
            
            # Simple weighted average
            return (relevance * 0.5) + (confidence * 0.3) + (trust * 0.2)
        
        return sorted(candidates, key=rank_score, reverse=True)
    
    def _compute_completeness(self, candidates: list[Candidate]) -> float:
        """
        Heuristic completeness score.
        
        Based on:
        - Number of candidates
        - Average confidence
        - Presence of conflicts
        """
        if not candidates:
            return 0.0
        
        # More candidates = more complete (up to a point)
        candidate_score = min(len(candidates) / 5.0, 1.0)
        
        # Higher average confidence = more complete
        avg_confidence = sum(c.chunk.confidence for c in candidates) / len(candidates)
        
        # Weighted combination
        return (candidate_score * 0.4) + (avg_confidence * 0.6)

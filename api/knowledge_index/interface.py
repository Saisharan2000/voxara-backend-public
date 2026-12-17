"""
Slice 14 — Protocol Definitions (FROZEN)

Interfaces for dependency injection and testing.
"""

from typing import Protocol

from .models import (
    KnowledgeChunk,
    Candidate,
    CandidateSet,
    ConflictGroup,
    AmbiguityGroup,
    RetrievalRequest,
    RetrievalResult,
    MemoryProposal,
    TimeRange,
)


class ChunkStore(Protocol):
    """
    Storage interface for knowledge chunks.
    
    This is READ-ONLY from Slice 13's perspective.
    Writes come from Slice 15 (Persistence layer, future).
    """
    
    def get_chunk(self, chunk_id: str) -> KnowledgeChunk | None:
        """Retrieve chunk by ID."""
        ...
    
    def get_chunks(self, chunk_ids: list[str]) -> list[KnowledgeChunk]:
        """Retrieve multiple chunks by ID."""
        ...
    
    def list_all_chunks(self) -> list[KnowledgeChunk]:
        """List all chunks (for debugging/testing only)."""
        ...


class ConflictDetector(Protocol):
    """
    Detects contradictions between knowledge chunks.
    
    Conflicts are:
    - Explicit, not implicit
    - Preserved, not resolved
    - Non-judgmental
    - First-class objects
    """
    
    def detect_conflicts(
        self,
        chunks: list[KnowledgeChunk]
    ) -> list[ConflictGroup]:
        """
        Detect conflicts among chunks.
        
        Never resolves conflicts - only detects and structures them.
        """
        ...
    
    def check_conflict(
        self,
        chunk1: KnowledgeChunk,
        chunk2: KnowledgeChunk
    ) -> ConflictGroup | None:
        """Check if two chunks conflict."""
        ...


class AmbiguityResolver(Protocol):
    """
    Detects ambiguities and generates clarification prompts.
    
    Does NOT resolve ambiguities - only identifies them.
    """
    
    def detect_ambiguities(
        self,
        chunks: list[KnowledgeChunk],
        query_text: str
    ) -> list[AmbiguityGroup]:
        """
        Detect ambiguities in retrieval results.
        
        Returns clarification prompts, not resolutions.
        """
        ...


class RetrievalEngine(Protocol):
    """
    Multi-index retrieval engine.
    
    Stages:
    1. Symbolic pass (deterministic)
    2. Temporal filtering
    3. Constraint filtering
    4. Conflict expansion
    5. Ambiguity expansion
    6. Semantic fallback (optional)
    7. Ranking (not truth)
    8. CandidateSet assembly
    
    Must be:
    - Deterministic (same input → same output)
    - Stateless (no side effects)
    - Conflict-preserving (never collapse)
    - Provenance-preserving (always traceable)
    """
    
    def retrieve(
        self,
        request: RetrievalRequest
    ) -> RetrievalResult:
        """
        Execute retrieval query.
        
        Returns CandidateSet with:
        - Multiple candidates
        - Conflicts
        - Ambiguities
        - Provenance
        - Diagnostics
        """
        ...


class KnowledgeIndex(Protocol):
    """
    Main interface to Slice 14.
    
    This is what Slice 13 (Knowledge Agent) calls.
    
    Responsibilities:
    - Query knowledge
    - Return candidates (not answers)
    - Preserve conflicts
    - Preserve ambiguity
    - Provide provenance
    
    NOT responsible for:
    - Reasoning (Slice 13)
    - Deciding truth (Slice 13)
    - Resolving conflicts (user + Slice 13)
    - Mutations (Slice 15, future)
    - Enforcement (Slice 11)
    - Billing (Slice 12)
    """
    
    def query(
        self,
        request: RetrievalRequest
    ) -> RetrievalResult:
        """
        Query knowledge index.
        
        This is the primary interface for Slice 13.
        
        Returns:
        - CandidateSet (never single answer)
        - Conflicts (if any)
        - Ambiguities (if any)
        - Provenance (always)
        - Diagnostics
        """
        ...
    
    def get_chunk(self, chunk_id: str) -> KnowledgeChunk | None:
        """Retrieve chunk by ID (for explanation/debugging)."""
        ...
    
    def get_conflicts_for_chunk(
        self,
        chunk_id: str
    ) -> list[ConflictGroup]:
        """Get all conflicts involving a chunk."""
        ...
    
    def get_related_chunks(
        self,
        chunk_id: str,
        relation_types: list[str] | None = None
    ) -> list[KnowledgeChunk]:
        """Get chunks related to this chunk."""
        ...
    
    def propose_memory_update(
        self,
        proposal: MemoryProposal
    ) -> dict:
        """
        Propose a memory update (future integration with Slice 13).
        
        This does NOT execute the update.
        It only validates and structures the proposal.
        
        Actual execution requires:
        - User consent
        - External approval (Slice 15)
        """
        ...


class SymbolicIndex(Protocol):
    """
    Exact-match index for deterministic retrieval.
    
    Maps: keyword → Set[chunk_id]
    """
    
    def lookup(self, key: str) -> list[str]:
        """Exact match lookup."""
        ...
    
    def add(self, key: str, chunk_id: str) -> None:
        """Add mapping."""
        ...


class TemporalIndex(Protocol):
    """
    Time-aware index for temporal queries.
    
    Supports: before, after, during, overlapping.
    """
    
    def query_range(self, time_range: TimeRange) -> list[str]:
        """Find chunks in time range."""
        ...
    
    def query_before(self, timestamp: str) -> list[str]:
        """Find chunks before timestamp."""
        ...
    
    def query_after(self, timestamp: str) -> list[str]:
        """Find chunks after timestamp."""
        ...


class SemanticIndex(Protocol):
    """
    Vector-based similarity index (fallback only).
    
    Rules:
    - Never override symbolic
    - Never collapse contradictions
    - Never treated as ground truth
    - Used only when symbolic fails
    """
    
    def search(
        self,
        query_embedding: list[float],
        top_k: int = 5
    ) -> list[tuple[str, float]]:
        """
        Search by embedding similarity.
        
        Returns: [(chunk_id, similarity_score), ...]
        """
        ...
    
    def add(
        self,
        chunk_id: str,
        embedding: list[float]
    ) -> None:
        """Add chunk embedding."""
        ...

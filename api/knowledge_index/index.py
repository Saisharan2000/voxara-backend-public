"""
Slice 14 — Main Knowledge Index Implementation

Entry point for Slice 13 to access memory.
"""

from .models import (
    KnowledgeChunk,
    ConflictGroup,
    RetrievalRequest,
    RetrievalResult,
    MemoryProposal,
)
from .interface import (
    KnowledgeIndex,
    ChunkStore,
    RetrievalEngine,
)


class KnowledgeIndexImpl:
    """
    Main implementation of Knowledge Index (FROZEN interface).
    
    This is what Slice 13 (Knowledge Agent) calls.
    
    Responsibilities:
    - Query knowledge (read-only)
    - Return candidates (not answers)
    - Preserve conflicts
    - Preserve ambiguity
    - Provide provenance
    
    NOT responsible for:
    - Reasoning (Slice 13)
    - Deciding truth (Slice 13)
    - Resolving conflicts (user + Slice 13)
    - Mutations (Slice 15, future)
    """
    
    def __init__(
        self,
        chunk_store: ChunkStore,
        retrieval_engine: RetrievalEngine,
    ):
        """
        Initialize knowledge index.
        
        Args:
            chunk_store: Storage backend for chunks
            retrieval_engine: Multi-index retrieval engine
        """
        self._store = chunk_store
        self._retrieval = retrieval_engine
        
        # Conflict index (in-memory for V1)
        # TODO: Move to persistent storage
        self._conflict_index: dict[str, list[ConflictGroup]] = {}
        
        # Relation index (in-memory for V1)
        # TODO: Move to persistent storage
        self._relation_index: dict[str, list[str]] = {}
    
    def query(self, request: RetrievalRequest) -> RetrievalResult:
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
        return self._retrieval.retrieve(request)
    
    def get_chunk(self, chunk_id: str) -> KnowledgeChunk | None:
        """Retrieve chunk by ID (for explanation/debugging)."""
        return self._store.get_chunk(chunk_id)
    
    def get_conflicts_for_chunk(
        self,
        chunk_id: str
    ) -> list[ConflictGroup]:
        """
        Get all conflicts involving a chunk.
        
        Returns conflicts where chunk_id appears in conflicting_chunks.
        """
        return self._conflict_index.get(chunk_id, [])
    
    def get_related_chunks(
        self,
        chunk_id: str,
        relation_types: list[str] | None = None
    ) -> list[KnowledgeChunk]:
        """
        Get chunks related to this chunk.
        
        Uses relation index to find connected chunks.
        """
        related_ids = self._relation_index.get(chunk_id, [])
        
        if not related_ids:
            return []
        
        chunks = self._store.get_chunks(related_ids)
        
        # Filter by relation type if specified
        # TODO: Implement relation type filtering when RelationEdge index is built
        
        return chunks
    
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
        
        Returns:
        - validation_result: dict with status, warnings, impact
        """
        # Validation only - no execution
        result = {
            "proposal_id": proposal.proposal_id,
            "status": "pending_approval",
            "valid": True,
            "warnings": [],
            "impact": self._estimate_impact(proposal),
        }
        
        # Check for conflicts with existing knowledge
        if proposal.after_state:
            # TODO: Run conflict detection
            # TODO: Estimate confidence changes
            pass
        
        return result
    
    def _estimate_impact(self, proposal: MemoryProposal) -> dict:
        """
        Estimate impact of proposed memory update.
        
        Returns:
        - affected_chunks: count
        - new_conflicts: count
        - confidence_changes: list
        """
        # Placeholder for V1
        return {
            "affected_chunks": 0,
            "new_conflicts": 0,
            "confidence_changes": [],
        }
    
    # ========================================================================
    # Test Helpers (for testing only - not part of frozen interface)
    # ========================================================================
    
    def _add_test_chunk(self, chunk: KnowledgeChunk) -> None:
        """Add chunk to store (TEST ONLY)."""
        if hasattr(self._store, 'add_chunk'):
            self._store.add_chunk(chunk)  # type: ignore
    
    def _clear_test_store(self) -> None:
        """Clear all chunks (TEST ONLY)."""
        if hasattr(self._store, 'clear'):
            self._store.clear()  # type: ignore
        self._conflict_index.clear()
        self._relation_index.clear()

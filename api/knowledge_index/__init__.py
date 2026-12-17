"""
Slice 14 — Knowledge Indexing & Retrieval

Memory substrate for Slice 13 (Knowledge Agent).

This module provides:
- Knowledge chunk storage & retrieval
- Multi-index architecture (symbolic, temporal, semantic, etc.)
- Conflict & ambiguity preservation
- Provenance tracking
- Deterministic retrieval

This is NOT:
- A reasoning system (that's Slice 13)
- A decision system
- A vector search wrapper
- A truth arbiter

Frozen Version: 1.0.0
"""

from .models import (
    # Core atoms
    KnowledgeChunk,
    SourceRef,
    Candidate,
    CandidateSet,
    ConflictGroup,
    AmbiguityGroup,
    RelationEdge,
    
    # Requests/Responses
    RetrievalRequest,
    RetrievalResult,
    QueryTrace,
    TimeRange,
    
    # Enumerations
    ClaimType,
    Modality,
    Polarity,
    MatchType,
    ConflictType,
    AmbiguityType,
    SourceType,
    RelationType,
)

from .interface import (
    KnowledgeIndex,
    ChunkStore,
    ConflictDetector,
    AmbiguityResolver,
    RetrievalEngine,
)

__version__ = "1.0.0"
__all__ = [
    # Core models
    "KnowledgeChunk",
    "SourceRef",
    "Candidate",
    "CandidateSet",
    "ConflictGroup",
    "AmbiguityGroup",
    "RelationEdge",
    
    # Retrieval
    "RetrievalRequest",
    "RetrievalResult",
    "QueryTrace",
    "TimeRange",
    
    # Enums
    "ClaimType",
    "Modality",
    "Polarity",
    "MatchType",
    "ConflictType",
    "AmbiguityType",
    "SourceType",
    "RelationType",
    
    # Interfaces
    "KnowledgeIndex",
    "ChunkStore",
    "ConflictDetector",
    "AmbiguityResolver",
    "RetrievalEngine",
]

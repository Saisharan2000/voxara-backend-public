"""
Slice 14 — Data Models (FROZEN)

Immutable data contracts for knowledge indexing & retrieval.

All models use @dataclass(frozen=True) for immutability.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


# ============================================================================
# Enumerations (FROZEN)
# ============================================================================

class ClaimType(Enum):
    """Type of knowledge claim."""
    FACT = "fact"
    EVENT = "event"
    DEFINITION = "definition"
    OPINION = "opinion"
    HYPOTHESIS = "hypothesis"
    INTERPRETATION = "interpretation"
    OBSERVATION = "observation"


class Modality(Enum):
    """Epistemic modality of claim."""
    ASSERTED = "asserted"        # Stated as true
    INFERRED = "inferred"         # Derived
    REPORTED = "reported"         # Quoted
    HYPOTHESIZED = "hypothesized" # Speculative


class Polarity(Enum):
    """Polarity of claim."""
    POSITIVE = "positive"  # Affirmed
    NEGATED = "negated"    # Negated


class MatchType(Enum):
    """How a candidate was retrieved."""
    SYMBOLIC = "symbolic"  # Exact match
    SEMANTIC = "semantic"  # Embedding similarity
    HYBRID = "hybrid"      # Both


class ConflictType(Enum):
    """Type of contradiction."""
    TEMPORAL = "temporal"              # Time mismatch
    LOGICAL = "logical"                # Logical inconsistency
    SOURCE = "source"                  # Source disagreement
    NEGATION = "negation"              # Direct negation
    MUTUAL_EXCLUSION = "mutual_exclusion"  # Cannot coexist


class AmbiguityType(Enum):
    """Type of ambiguity."""
    REFERENTIAL = "referential"  # Unclear reference
    TEMPORAL = "temporal"        # Time ambiguity
    SEMANTIC = "semantic"        # Multiple meanings
    SCOPE = "scope"              # Unclear scope


class SourceType(Enum):
    """Type of knowledge source."""
    TRANSCRIPT = "transcript"
    DOCUMENT = "document"
    USER = "user"
    INFERENCE = "inference"
    EXTERNAL = "external"


class RelationType(Enum):
    """Type of relationship between chunks."""
    CAUSES = "causes"
    CONTRADICTS = "contradicts"
    SUPPORTS = "supports"
    DEFINES = "defines"
    CONTAINS = "contains"
    PRECEDES = "precedes"
    FOLLOWS = "follows"


# ============================================================================
# Helper Types
# ============================================================================

@dataclass(frozen=True)
class TimeRange:
    """Temporal scope."""
    start: datetime | None = None
    end: datetime | None = None
    
    def __post_init__(self):
        if self.start and self.end and self.start > self.end:
            raise ValueError("start must be before end")


@dataclass(frozen=True)
class QueryTrace:
    """Diagnostic trace for retrieval."""
    query_text: str
    stages_executed: list[str]
    symbolic_hits: int
    semantic_hits: int
    conflict_expansions: int
    ambiguity_detections: int
    execution_time_ms: float


# ============================================================================
# Core Models (FROZEN)
# ============================================================================

@dataclass(frozen=True)
class SourceRef:
    """
    Provenance reference for a knowledge chunk.
    
    Every chunk must be traceable to its source.
    """
    source_id: str
    source_type: SourceType
    source_uri: str
    
    # Optional metadata
    author: str | None = None
    captured_at: datetime | None = None
    ingestion_time: datetime = field(default_factory=datetime.now)
    trust_level: float = 0.5  # [0.0-1.0] Heuristic only
    version_ref: str | None = None
    chunk_offset: int | None = None  # Location in source


@dataclass(frozen=True)
class KnowledgeChunk:
    """
    Smallest unit of memory (FROZEN).
    
    Represents one atomic claim with full provenance.
    
    Design principles:
    - Immutable (frozen=True)
    - One assertion per chunk
    - No conjunctions, no causal chains
    - Full provenance required
    - Append-only in storage
    """
    # Identity
    chunk_id: str
    
    # Content
    content: str
    
    # Structure
    claim_type: ClaimType
    modality: Modality
    polarity: Polarity
    
    # Provenance (required)
    source_ref: SourceRef
    confidence: float  # [0.0-1.0]
    created_at: datetime = field(default_factory=datetime.now)
    
    # Optional fields
    normalized_form: str | None = None
    entity_refs: list[str] = field(default_factory=list)
    temporal_scope: TimeRange | None = None
    spatial_scope: str | None = None
    validity_window: TimeRange | None = None
    tags: list[str] = field(default_factory=list)
    embedding: list[float] | None = None
    
    def __post_init__(self):
        """Validate constraints."""
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError("confidence must be in [0.0, 1.0]")
        if self.confidence == 1.0:
            raise ValueError("confidence cannot be 1.0 (absolute certainty forbidden)")


@dataclass(frozen=True)
class RelationEdge:
    """
    Relationship between two knowledge chunks.
    
    Tracks how claims connect (causation, contradiction, support, etc.).
    """
    from_chunk_id: str
    to_chunk_id: str
    relation_type: RelationType
    confidence: float  # [0.0-1.0]
    created_at: datetime = field(default_factory=datetime.now)
    source_ref: SourceRef | None = None


@dataclass(frozen=True)
class ConflictGroup:
    """
    Explicit contradiction between chunks.
    
    Conflicts are first-class objects, not errors.
    They are never hidden, never auto-resolved.
    """
    conflict_id: str
    conflicting_chunks: list[str]  # chunk_ids
    conflict_type: ConflictType
    description: str
    detected_by: str  # Rule or method name
    created_at: datetime = field(default_factory=datetime.now)
    severity: str = "medium"  # low, medium, high


@dataclass(frozen=True)
class AmbiguityGroup:
    """
    Multiple interpretations or unclear references.
    
    Ambiguity is preserved, not resolved implicitly.
    """
    ambiguity_id: str
    ambiguous_phrase: str
    possible_chunks: list[str]  # chunk_ids
    ambiguity_type: AmbiguityType
    clarification_prompt: str
    created_at: datetime = field(default_factory=datetime.now)


@dataclass(frozen=True)
class Candidate:
    """
    One possible answer unit.
    
    Part of a CandidateSet returned by retrieval.
    """
    chunk: KnowledgeChunk
    relevance_score: float  # [0.0-1.0]
    match_type: MatchType
    
    # Explanation
    explanation_refs: list[str] = field(default_factory=list)
    
    # Conflicts & ambiguities
    conflict_refs: list[str] = field(default_factory=list)
    ambiguity_refs: list[str] = field(default_factory=list)
    
    # Provenance chain
    provenance_chain: list[SourceRef] = field(default_factory=list)


@dataclass(frozen=True)
class CandidateSet:
    """
    Result of retrieval query.
    
    NEVER return a single answer - always return a set with:
    - Multiple candidates
    - Conflicts (if any)
    - Ambiguities (if any)
    - Provenance
    - Diagnostics
    """
    candidates: list[Candidate]
    conflicts: list[ConflictGroup]
    ambiguities: list[AmbiguityGroup]
    query_trace: QueryTrace
    retrieval_time: datetime = field(default_factory=datetime.now)
    completeness_score: float = 0.0  # Heuristic [0.0-1.0]


# ============================================================================
# Request/Response Models
# ============================================================================

@dataclass(frozen=True)
class RetrievalRequest:
    """
    Query input to Slice 14.
    
    Defines what to retrieve and how.
    """
    query_text: str
    top_k: int = 5
    strict_mode: bool = True  # Symbolic-first
    allow_conflicts: bool = True
    require_provenance: bool = True
    
    # Optional constraints
    structured_query: dict | None = None
    entity_constraints: list[str] | None = None
    temporal_constraints: TimeRange | None = None
    source_constraints: list[str] | None = None
    claim_type_filter: list[ClaimType] | None = None


@dataclass(frozen=True)
class RetrievalResult:
    """
    Query output from Slice 14.
    
    Contains CandidateSet + diagnostics.
    """
    candidate_set: CandidateSet
    
    # Diagnostics
    diagnostics: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    completeness_score: float = 0.0  # Heuristic [0.0-1.0]
    created_at: datetime = field(default_factory=datetime.now)


# ============================================================================
# Memory Proposal Models (for future integration with Slice 13)
# ============================================================================

@dataclass(frozen=True)
class MemoryProposal:
    """
    Proposed change to memory (never executed automatically).
    
    All memory mutations must be proposed, not executed.
    """
    proposal_id: str
    proposal_type: str  # add, revise, merge, retract, fork
    
    # State
    before_state: KnowledgeChunk | None = None
    after_state: KnowledgeChunk | None = None
    
    # Justification
    reason: str = ""
    consequence: str = ""
    confidence_delta: float = 0.0
    
    # Metadata
    reversible: bool = True
    requires_consent: bool = True
    created_at: datetime = field(default_factory=datetime.now)

"""
Slice 13 — Knowledge Agent Data Models

Frozen contracts for knowledge representation, conflicts, and reasoning.

These models are IMMUTABLE (frozen=True) to ensure:
- Deterministic reasoning
- Audit trails
- Conflict preservation
- Safe concurrency
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Literal


# ============================================================================
# Knowledge Node Types
# ============================================================================

class KnowledgeNodeType(Enum):
    """Types of knowledge primitives (FROZEN)."""
    
    FACT = "fact"                    # Atomic verifiable statement
    CLAIM = "claim"                  # Someone said something
    EVENT = "event"                  # Something happened
    ENTITY = "entity"                # Person, place, thing
    CONCEPT = "concept"              # Abstract idea
    RULE = "rule"                    # If-then logic
    RELATION = "relation"            # A → B connection
    BELIEF = "belief"                # User belief
    ASSUMPTION = "assumption"        # Weakly grounded
    QUESTION = "question"            # Unresolved inquiry
    RESOLUTION = "resolution"        # Conflict resolution


class CertaintyLabel(Enum):
    """Certainty levels (FROZEN)."""
    
    CERTAIN = "certain"
    PROBABLE = "probable"
    SPECULATIVE = "speculative"
    DISPUTED = "disputed"
    UNKNOWN = "unknown"


class Polarity(Enum):
    """Statement polarity (FROZEN)."""
    
    POSITIVE = "positive"      # X is true
    NEGATIVE = "negative"      # X is false
    NEUTRAL = "neutral"        # No assertion


class Modality(Enum):
    """How knowledge was obtained (FROZEN)."""
    
    ASSERTED = "asserted"           # Stated directly
    INFERRED = "inferred"           # Derived from reasoning
    HYPOTHETICAL = "hypothetical"   # Speculative


class SourceType(Enum):
    """Knowledge source types (FROZEN)."""
    
    TRANSCRIPT = "transcript"
    DOCUMENT = "document"
    USER = "user"
    INFERENCE = "inference"
    WEB = "web"


class VerificationMethod(Enum):
    """How knowledge was verified (FROZEN)."""
    
    EXPLICIT = "explicit"       # User confirmed
    IMPLICIT = "implicit"       # User behavior
    AUTOMATIC = "automatic"     # System confidence


# ============================================================================
# Conflict & Ambiguity Types
# ============================================================================

class ConflictType(Enum):
    """Types of knowledge conflicts (FROZEN)."""
    
    # Logical conflicts
    MUTUAL_EXCLUSION = "mutual_exclusion"
    NEGATION = "negation"
    INCOMPATIBLE_STATES = "incompatible_states"
    
    # Temporal conflicts
    OVERLAPPING_EVENTS = "overlapping_events"
    ORDERING_CONFLICT = "ordering_conflict"
    DURATION_CONFLICT = "duration_conflict"
    
    # Causal conflicts
    CAUSE_MISMATCH = "cause_mismatch"
    EFFECT_MISMATCH = "effect_mismatch"
    CIRCULAR_CAUSALITY = "circular_causality"
    
    # Source conflicts
    AUTHORITY_DISAGREEMENT = "authority_disagreement"
    SOURCE_CREDIBILITY = "source_credibility"
    USER_VS_DOCUMENT = "user_vs_document"
    
    # Semantic ambiguity
    POLYSEMY = "polysemy"
    PRONOUN_RESOLUTION = "pronoun_resolution"
    REFERENT_UNCLEAR = "referent_unclear"
    
    # Granularity conflicts
    COARSE_VS_FINE = "coarse_vs_fine"
    ABSTRACT_VS_CONCRETE = "abstract_vs_concrete"
    
    # Confidence conflicts
    HIGH_VS_LOW_CONFIDENCE = "high_vs_low_confidence"
    CERTAINTY_MISMATCH = "certainty_mismatch"


class ConflictScope(Enum):
    """Scope of conflict (FROZEN)."""
    
    LOCAL = "local"      # Within single document
    GLOBAL = "global"    # Across sources


class ConflictSeverity(Enum):
    """How critical the conflict is (FROZEN)."""
    
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ConflictStatus(Enum):
    """Conflict resolution state (FROZEN)."""
    
    NONE = "none"
    UNRESOLVED = "unresolved"
    RESOLVED = "resolved"
    DEFERRED = "deferred"
    IGNORED = "ignored"


class ResolutionMethod(Enum):
    """How conflict was resolved (FROZEN)."""
    
    USER_ASSERTION = "user_assertion"
    EVIDENCE_DOMINANCE = "evidence_dominance"
    TEMPORAL_OVERRIDE = "temporal_override"
    MAJORITY = "majority"
    AUTHORITY_OVERRIDE = "authority_override"
    MODEL_INFERENCE = "model_inference"
    DEFERRED = "deferred"


class DetectionSource(Enum):
    """What detected the conflict (FROZEN)."""
    
    RULE = "rule"
    USER = "user"
    MODEL = "model"
    HEURISTIC = "heuristic"


class AmbiguityType(Enum):
    """Types of ambiguity (FROZEN)."""
    
    REFERENTIAL = "referential"    # Who is "he"?
    TEMPORAL = "temporal"          # When exactly?
    SPATIAL = "spatial"            # Where exactly?
    CAUSAL = "causal"              # Why did it happen?
    INTENTIONAL = "intentional"    # Was it intentional?
    MODAL = "modal"                # Could/would/should


# ============================================================================
# Core Data Models (FROZEN)
# ============================================================================

@dataclass(frozen=True)
class TimeRange:
    """Time period for queries."""
    
    start: datetime
    end: datetime


@dataclass(frozen=True)
class SourceRef:
    """Reference to a knowledge source."""
    
    source_id: str
    source_type: SourceType
    confidence: float
    excerpt: str | None = None


@dataclass(frozen=True)
class KnowledgeNode:
    """
    Atomic unit of knowledge (FROZEN).
    
    Every piece of information in the system becomes a KnowledgeNode.
    Nodes are immutable, append-only, and fully traceable.
    """
    
    # Identity (required)
    id: str
    type: KnowledgeNodeType
    
    # Content (required)
    content: str
    normalized: str
    confidence: float  # 0.0 → 1.0
    
    # Content (optional)
    language: str = "en"
    
    # Semantics (optional)
    certainty_label: CertaintyLabel = CertaintyLabel.PROBABLE
    polarity: Polarity = Polarity.POSITIVE
    modality: Modality = Modality.ASSERTED
    
    # Provenance (optional)
    source_ids: list[str] = field(default_factory=list)
    source_type: SourceType = SourceType.INFERENCE
    created_at: datetime = field(default_factory=datetime.now)
    derived_from: list[str] | None = None
    
    # Validation (optional)
    user_verified: bool = False
    verified_at: datetime | None = None
    verification_method: VerificationMethod | None = None
    
    # Conflict Tracking (optional)
    conflicts_with: list[str] = field(default_factory=list)
    conflict_type: ConflictType | None = None
    conflict_status: ConflictStatus = ConflictStatus.NONE
    
    # Temporal (optional)
    start_time: datetime | None = None
    end_time: datetime | None = None
    time_confidence: float | None = None
    
    # Relational (optional)
    subject: str | None = None
    predicate: str | None = None
    object: str | None = None
    relation_confidence: float | None = None


@dataclass(frozen=True)
class ConflictNode:
    """
    Explicit representation of contradiction (FROZEN).
    
    Conflicts are first-class entities, not bugs.
    """
    
    # Identity
    id: str
    
    # Participants
    node_ids: list[str]
    conflict_type: ConflictType
    conflict_scope: ConflictScope
    severity: ConflictSeverity
    
    # Semantics
    description: str
    detected_by: DetectionSource
    detection_confidence: float
    
    # Resolution
    status: ConflictStatus = ConflictStatus.UNRESOLVED
    resolution_method: ResolutionMethod | None = None
    resolution_node_id: str | None = None
    resolved_at: datetime | None = None
    
    # Safety
    user_notified: bool = False
    requires_user_action: bool = True
    blocking: bool = True


@dataclass(frozen=True)
class AmbiguityNode:
    """
    Multiple valid interpretations (FROZEN).
    
    Ambiguity ≠ Contradiction. Multiple meanings possible.
    """
    
    id: str
    ambiguity_type: AmbiguityType
    possible_interpretations: list[str]
    confidence_distribution: dict[str, float]
    requires_user_resolution: bool
    blocking: bool


@dataclass(frozen=True)
class AmbiguitySignal:
    """
    Signal that ambiguity was detected.
    """
    
    conflicting_facts: list[str]
    ambiguity_type: AmbiguityType
    description: str


# ============================================================================
# Query & Response Models (FROZEN)
# ============================================================================

@dataclass(frozen=True)
class KnowledgeQuery:
    """
    User question with context (FROZEN).
    """
    
    user_id: str
    question: str
    context_ids: list[str]
    modality: Literal["voice", "text"]
    requested_depth: Literal["brief", "detailed", "pedagogical"]


@dataclass(frozen=True)
class KnowledgeContext:
    """
    Context for knowledge operations (FROZEN).
    """
    
    transcript_ids: list[str]
    document_ids: list[str]
    temporal_scope: TimeRange | None = None


@dataclass(frozen=True)
class ReasoningStep:
    """Single step in reasoning trace."""
    
    step_type: str
    description: str
    confidence: float


@dataclass(frozen=True)
class ReasoningTrace:
    """
    How the system reached a conclusion (FROZEN).
    """
    
    steps: list[ReasoningStep]
    depth: int
    model: str


@dataclass(frozen=True)
class Explanation:
    """
    Why this answer (FROZEN).
    """
    
    narrative: str
    steps: list[str]
    assumptions: list[str]
    sources: list[SourceRef]


@dataclass(frozen=True)
class KnowledgeResponse:
    """
    Answer with full reasoning (FROZEN).
    """
    
    answer: str
    confidence: float
    sources: list[SourceRef]
    reasoning_trace: ReasoningTrace
    unresolved_ambiguities: list[AmbiguitySignal]
    explanation: Explanation


@dataclass(frozen=True)
class ConflictReport:
    """
    Summary of detected conflicts (FROZEN).
    """
    
    conflicts: list[ConflictNode]
    severity: ConflictSeverity


@dataclass(frozen=True)
class ClarificationPrompt:
    """
    Question to resolve ambiguity (FROZEN).
    """
    
    question: str
    options: list[str]
    explanation: str
    confidence_impact: dict[str, float] = field(default_factory=dict)


# ============================================================================
# Memory & Learning Models (FROZEN)
# ============================================================================

@dataclass(frozen=True)
class ProposedFact:
    """Proposed knowledge update."""
    
    content: str
    confidence: float
    sources: list[SourceRef]


@dataclass(frozen=True)
class MemoryProposal:
    """
    Proposed memory update (requires consent) (FROZEN).
    """
    
    proposed_facts: list[ProposedFact]
    justification: str
    confidence: float


@dataclass(frozen=True)
class MemoryProposalResult:
    """
    Result of memory proposal (FROZEN).
    """
    
    accepted: bool
    reason: str | None = None


# ============================================================================
# Error Models (FROZEN)
# ============================================================================

class KnowledgeErrorType(Enum):
    """Error types (FROZEN)."""
    
    INSUFFICIENT_CONTEXT = "insufficient_context"
    CONFLICT_UNRESOLVED = "conflict_unresolved"
    SAFETY_BLOCKED = "safety_blocked"
    LOW_CONFIDENCE = "low_confidence"
    OUT_OF_SCOPE = "out_of_scope"


@dataclass(frozen=True)
class KnowledgeError:
    """
    Structured error (FROZEN).
    """
    
    type: KnowledgeErrorType
    message: str
    recoverable: bool

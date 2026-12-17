# Slice 13 — Knowledge Agent (FROZEN) 🔒

**Version:** 1.0.0  
**Status:** FROZEN ❄️  
**Freeze Date:** 2026-01-15  

## Executive Summary

Slice 13 is the **Knowledge Reasoning & Learning Agent** — the cognitive core of the product. This is NOT a chatbot wrapper. This is a structured reasoning system that:

- Reasons over transcripts and documents
- Detects and surfaces contradictions
- Handles ambiguity explicitly
- Learns with user consent
- Explains all conclusions
- Never hallucinates certainty

## Authority Boundaries (LOCKED)

### What Slice 13 CAN Do ✅

- **Analyze** knowledge from transcripts and documents
- **Reason** symbolically over knowledge graphs
- **Detect** conflicts and contradictions
- **Explain** reasoning with source attribution
- **Ask** clarifying questions
- **Propose** memory updates (with consent)
- **Surface** uncertainty explicitly
- **Track** confidence scores

### What Slice 13 CANNOT Do ❌

- **Enforce** policies
- **Mutate** persistent state
- **Write** to database
- **Deduct** credits
- **Call** Stripe
- **Trigger** background jobs
- **Kill** sessions
- **Learn** implicitly without consent
- **Act** autonomously
- **Make** decisions for the user

## Core Principles (FROZEN)

1. **Deterministic:** Same input → same output
2. **Stateless:** No hidden state between calls
3. **Explainable:** Every answer has a traceable reasoning path
4. **Non-coercive:** Never persuades or manipulates
5. **Conflict-explicit:** Contradictions are surfaced, never hidden
6. **Consent-based:** Learning requires explicit user approval
7. **Read-only:** Cannot mutate any persistent state
8. **Advisory-only:** Suggestions, not commands

## Knowledge Data Model (FROZEN)

### KnowledgeNode

The atomic unit of understanding.

```python
@dataclass(frozen=True)
class KnowledgeNode:
    """Immutable knowledge primitive."""
    
    # Identity
    id: str
    type: KnowledgeNodeType
    
    # Content
    content: str
    normalized: str
    language: str = "en"
    
    # Semantics
    confidence: float  # 0.0 → 1.0
    certainty_label: CertaintyLabel
    polarity: Polarity
    modality: Modality
    
    # Provenance
    source_ids: list[str]
    source_type: SourceType
    created_at: datetime
    derived_from: list[str] | None = None
    
    # Validation
    user_verified: bool = False
    verified_at: datetime | None = None
    verification_method: VerificationMethod | None = None
    
    # Conflict Tracking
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
```

### KnowledgeNodeType (ENUM - LOCKED)

```python
class KnowledgeNodeType(Enum):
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
```

## Conflict & Ambiguity Taxonomy (FROZEN)

### ConflictNode

```python
@dataclass(frozen=True)
class ConflictNode:
    """Represents explicit contradiction between knowledge nodes."""
    
    id: str
    node_ids: list[str]
    conflict_type: ConflictType
    conflict_scope: ConflictScope
    severity: ConflictSeverity
    
    description: str
    detected_by: DetectionSource
    detection_confidence: float
    
    status: ConflictStatus
    resolution_method: ResolutionMethod | None = None
    resolution_node_id: str | None = None
    resolved_at: datetime | None = None
    
    user_notified: bool = False
    requires_user_action: bool = True
    blocking: bool = True
```

### ConflictType (ENUM - LOCKED)

```python
class ConflictType(Enum):
    # Logical
    MUTUAL_EXCLUSION = "mutual_exclusion"
    NEGATION = "negation"
    INCOMPATIBLE_STATES = "incompatible_states"
    
    # Temporal
    OVERLAPPING_EVENTS = "overlapping_events"
    ORDERING_CONFLICT = "ordering_conflict"
    DURATION_CONFLICT = "duration_conflict"
    
    # Causal
    CAUSE_MISMATCH = "cause_mismatch"
    EFFECT_MISMATCH = "effect_mismatch"
    CIRCULAR_CAUSALITY = "circular_causality"
    
    # Source
    AUTHORITY_DISAGREEMENT = "authority_disagreement"
    SOURCE_CREDIBILITY = "source_credibility"
    USER_VS_DOCUMENT = "user_vs_document"
    
    # Semantic
    POLYSEMY = "polysemy"
    PRONOUN_RESOLUTION = "pronoun_resolution"
    REFERENT_UNCLEAR = "referent_unclear"
    
    # Granularity
    COARSE_VS_FINE = "coarse_vs_fine"
    ABSTRACT_VS_CONCRETE = "abstract_vs_concrete"
    
    # Confidence
    HIGH_VS_LOW_CONFIDENCE = "high_vs_low_confidence"
    CERTAINTY_MISMATCH = "certainty_mismatch"
```

### AmbiguityNode

```python
@dataclass(frozen=True)
class AmbiguityNode:
    """Represents multiple valid interpretations."""
    
    id: str
    ambiguity_type: AmbiguityType
    possible_interpretations: list[str]
    confidence_distribution: dict[str, float]
    requires_user_resolution: bool
    blocking: bool
```

## Knowledge Ingestion Pipeline (FROZEN)

```
Raw Input (Voice/Document)
   ↓
Segmentation
   ↓
Claim Extraction
   ↓
Entity Linking
   ↓
Concept Resolution
   ↓
Confidence Assignment
   ↓
Conflict Detection
   ↓
Ambiguity Detection
   ↓
Graph Write (via Slice 11)
```

**Key Rules:**
- Append-only (never overwrites)
- Preserves all conflicts
- Tracks provenance
- Assigns confidence
- No forced merging

## Query & Reasoning Pipeline (FROZEN)

```
User Question
   ↓
Intent Classification
   ↓
Concept Resolution
   ↓
Graph Traversal
   ↓
Claim Aggregation
   ↓
Conflict Detection
   ↓
Ambiguity Detection
   ↓
Answer Construction
   ↓
Explanation Generation
```

**Key Rules:**
- Deterministic traversal
- Source attribution mandatory
- Conflict surfaces immediately
- Never guesses on ambiguity
- Explains all reasoning

## Frozen Contracts

### Primary Interface

```python
class KnowledgeAgent(Protocol):
    """Public API for Knowledge Agent (FROZEN)."""
    
    def answer_query(
        self, 
        request: KnowledgeQuery
    ) -> KnowledgeResponse:
        """Answer user question with reasoning trace."""
        ...
    
    def detect_conflicts(
        self, 
        context: KnowledgeContext
    ) -> ConflictReport:
        """Detect contradictions in knowledge."""
        ...
    
    def propose_memory_update(
        self, 
        proposal: MemoryProposal
    ) -> MemoryProposalResult:
        """Propose knowledge update (requires consent)."""
        ...
    
    def generate_clarification(
        self, 
        ambiguity: AmbiguitySignal
    ) -> ClarificationPrompt:
        """Generate clarifying question for user."""
        ...
    
    def explain_reasoning(
        self, 
        trace: ReasoningTrace
    ) -> Explanation:
        """Explain how conclusion was reached."""
        ...
```

### Input Models (FROZEN)

```python
@dataclass(frozen=True)
class KnowledgeQuery:
    user_id: str
    question: str
    context_ids: list[str]
    modality: Literal["voice", "text"]
    requested_depth: Literal["brief", "detailed", "pedagogical"]

@dataclass(frozen=True)
class KnowledgeContext:
    transcript_ids: list[str]
    document_ids: list[str]
    temporal_scope: TimeRange | None = None

@dataclass(frozen=True)
class MemoryProposal:
    proposed_facts: list[ProposedFact]
    justification: str
    confidence: float
```

### Output Models (FROZEN)

```python
@dataclass(frozen=True)
class KnowledgeResponse:
    answer: str
    confidence: float
    sources: list[SourceRef]
    reasoning_trace: ReasoningTrace
    unresolved_ambiguities: list[AmbiguitySignal]
    explanation: Explanation

@dataclass(frozen=True)
class ConflictReport:
    conflicts: list[ConflictNode]
    severity: ConflictSeverity

@dataclass(frozen=True)
class ClarificationPrompt:
    question: str
    options: list[str]
    explanation: str
    confidence_impact: dict[str, float]

@dataclass(frozen=True)
class Explanation:
    narrative: str
    steps: list[str]
    assumptions: list[str]
    sources: list[SourceRef]
```

## Safety & Ethics Layer (FROZEN)

### Forbidden Knowledge Classes

Slice 13 MUST NEVER infer, store, or predict:

❌ Religion  
❌ Political alignment  
❌ Sexual orientation  
❌ Mental health diagnoses  
❌ Medical conditions  
❌ Criminal history  
❌ Immigration status  
❌ Psychological profiling  
❌ Behavioral manipulation patterns  

### Safety Rules

- **No hallucination without uncertainty marking**
- **No silent fact overwrites**
- **No conflicting claim merging**
- **Always expose ambiguity**
- **Always provide provenance**
- **Never pretend certainty**

### Consent Model

| Category | Requires Consent |
|----------|------------------|
| Fact correction | No |
| Preference learning | Yes |
| Long-term memory | Yes |
| Behavior patterning | Yes |
| Source weighting | Yes |

## Integration Boundaries (FROZEN)

### Who Can Call Slice 13

| Caller | Allowed | Purpose |
|--------|---------|---------|
| Slice 7 (REST) | ✅ | User Q&A |
| Slice 9 (Voice) | ✅ | Conversational clarification |
| Frontend | ❌ | Must go through API |
| Slice 8 (Streaming) | ❌ | Transport only |
| Slice 11 (Enforcement) | ❌ | Mutations only |
| Slice 12 (Stripe) | ❌ | External boundary |
| Background jobs | ❌ | No cognition |

### What Slice 13 Can Read

| Source | Allowed | Mode |
|--------|---------|------|
| Transcripts | ✅ | Read-only |
| Documents | ✅ | Read-only |
| Knowledge graph | ✅ | Read-only |
| Fact tables | ✅ | Read-only |
| Entitlements | ✅ | Read-only |
| Safety rules | ✅ | Mandatory |

### What Slice 13 CANNOT Access

❌ Billing info  
❌ Stripe objects  
❌ Credit balances  
❌ Plan prices  
❌ Subscription metadata  
❌ Enforcement state  
❌ Database write credentials  
❌ API keys  
❌ Network egress (except whitelisted)  

## Core Invariants (FROZEN)

These MUST always hold:

1. **Determinism:** Same input → same output
2. **Statelessness:** No hidden state between calls
3. **Transparency:** Every answer is explainable
4. **Non-deceptive:** Admits uncertainty, never hallucinate resolution
5. **Non-coercive:** No persuasion, influence, or dark patterns
6. **No implicit learning:** All learning explicit, gated, logged
7. **Conflict preservation:** Never silently merge contradictions
8. **Provenance tracking:** Every fact traces to source
9. **Reversibility:** All learning can be undone
10. **Privacy:** No sensitive trait inference

## Failure Modes (FROZEN)

When uncertain, Slice 13 MUST:

✅ Ask clarifying questions  
✅ Surface conflicts  
✅ Defer to user  
✅ Explain limitations  

NEVER:

❌ Guess  
❌ Assume  
❌ Merge silently  
❌ Hallucinate confidence  

## Violation Protocol

If any invariant is violated:

1. **Feature disabled**
2. **Error returned to user**
3. **Audit record created**
4. **Engineering alert triggered**
5. **Freeze revoked**

### Severity Levels

- **S0:** Cosmetic
- **S1:** UX inconsistency
- **S2:** Explainability violation
- **S3:** Safety violation
- **S4:** Authority breach
- **S5:** Side-effect breach

**S3+ → Automatic freeze revocation**

## Implementation Requirements

### Module Structure

```
api/knowledge_agent/
├── __init__.py         # Public exports
├── models.py           # Frozen dataclasses
├── interface.py        # Protocol definitions
├── graph.py            # Knowledge graph (internal)
├── ingestion.py        # Ingestion pipeline
├── reasoning.py        # Query & reasoning
├── conflict.py         # Conflict detection
├── clarification.py    # Clarification generation
├── explanation.py      # Explanation engine
├── memory.py           # Proposal logic
├── safety.py           # Ethics & safety layer
└── observability.py    # Tracing & logging
```

### Allowed Dependencies

- Slice 2 (Transcript state) - Read-only
- Persistence models - Read-only
- Slice 10 (Entitlements) - Read-only
- Safety engine - Mandatory
- Standard libraries

### Forbidden Dependencies

❌ Slice 1, 3, 4, 5, 6, 7, 8, 11, 12  
❌ Database clients (write)  
❌ Network clients  
❌ Stripe SDK  

## Testing Requirements

1. **Determinism tests:** Same input produces same output
2. **Safety tests:** Forbidden inference detection
3. **Conflict tests:** Contradictions surfaced correctly
4. **Ambiguity tests:** Clarification generation
5. **Explanation tests:** All answers traceable
6. **Privacy tests:** No sensitive trait inference
7. **Boundary tests:** No unauthorized calls
8. **Statelessness tests:** No hidden state

## Why This Matters

Slice 13 is NOT:
- A chatbot
- An LLM wrapper
- A vector search system

Slice 13 IS:
- A reasoning engine
- A contradiction detector
- A learning assistant
- A memory builder
- A cognitive partner

This is what differentiates the product from every other note-taking app.

## Freeze Status

🔒 **FROZEN**

| Component | Status |
|-----------|--------|
| Authority boundaries | 🔒 FROZEN |
| Data models | 🔒 FROZEN |
| Contracts | 🔒 FROZEN |
| Safety rules | 🔒 FROZEN |
| Integration boundaries | 🔒 FROZEN |
| Invariants | 🔒 FROZEN |

---

**This document is authoritative.**  
**Deviations require formal design review.**  
**Violations trigger freeze revocation.**

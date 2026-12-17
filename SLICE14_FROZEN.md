# Slice 14 — Knowledge Indexing & Retrieval (FROZEN)

**Version:** 1.0.0  
**Status:** 🔒 FROZEN  
**Date Frozen:** January 16, 2026  
**Integration:** Slice 13 (Knowledge Agent) - Read-only memory access

---

## Executive Summary

Slice 14 is the **memory substrate** for Slice 13 (Knowledge Agent). It is NOT a reasoning system, NOT a decision system, and NOT a vector search wrapper. It is a **retrieval, grounding, and provenance-preserving substrate**.

**Core Principle:** Slice 13 reasons. Slice 14 remembers.

---

## 1. Purpose & Responsibilities

### What Slice 14 Does
- ✅ Stores knowledge atoms (from transcripts & documents)
- ✅ Stores provenance (source, time, confidence)
- ✅ Supports deterministic lookup
- ✅ Supports semantic retrieval (embeddings)
- ✅ Supports symbolic retrieval (IDs, tags, relationships)
- ✅ Returns multiple competing candidates
- ✅ Preserves conflicts
- ✅ Preserves ambiguity
- ✅ Returns traceable evidence
- ✅ Provides read-only interface to Slice 13

### What Slice 14 Does NOT Do
- ❌ Decide truth
- ❌ Collapse contradictions
- ❌ Resolve ambiguity
- ❌ Modify knowledge (without consent)
- ❌ Learn implicitly
- ❌ Hallucinate
- ❌ Enforce policies
- ❌ Manage billing
- ❌ Handle entitlements

---

## 2. Authority Boundaries (FROZEN)

| Permission | Allowed |
|------------|---------|
| Store | ✅ (via Slice 15) |
| Index | ✅ |
| Retrieve | ✅ |
| Rank | ✅ |
| Return candidates | ✅ |
| Provide provenance | ✅ |
| Return contradictions | ✅ |
| Decide correctness | ❌ |
| Filter contradictions | ❌ |
| Mutate truth | ❌ |
| Collapse ambiguity | ❌ |
| Modify memory | ❌ |
| Enforce safety | ❌ |
| Enforce entitlements | ❌ |
| Deduct credits | ❌ |

**Critical Rule:** Slice 13 must NEVER bypass Slice 14 for memory access.

---

## 3. Integration with Other Slices

| Slice | Role | Boundary |
|-------|------|----------|
| **Slice 13** | Reasoning, conflict detection | Read-only access to Slice 14 |
| **Slice 14** | Memory, retrieval | Returns CandidateSets only |
| **Slice 15** | Persistence | Writes chunks (future) |
| **Slice 6** | Session state | No direct interaction |
| **Slice 7** | API boundary | Exposes retrieval endpoints |
| **Slice 10** | Entitlement checks | Guards access (external) |
| **Slice 11** | Enforcement | Policy checks (external) |
| **Slice 12** | Billing | Credits (external) |
| **Slice 9** | Voice agent | Query interface |

---

## 4. Core Data Models (FROZEN)

### 4.1 KnowledgeChunk
The smallest unit of memory. Represents one atomic claim.

```python
@dataclass(frozen=True)
class KnowledgeChunk:
    # Identity
    chunk_id: str
    
    # Content
    content: str
    normalized_form: str | None
    
    # Structure
    entity_refs: list[str]
    claim_type: ClaimType
    modality: Modality
    polarity: Polarity
    
    # Temporal
    temporal_scope: TimeRange | None
    spatial_scope: str | None
    
    # Provenance
    source_ref: SourceRef
    confidence: float  # [0.0–1.0]
    created_at: datetime
    validity_window: TimeRange | None
    
    # Retrieval
    tags: list[str]
    embedding: list[float] | None
```

### 4.2 SourceRef
Provenance tracking for every chunk.

```python
@dataclass(frozen=True)
class SourceRef:
    source_id: str
    source_type: SourceType  # transcript, document, user
    source_uri: str
    author: str | None
    captured_at: datetime
    ingestion_time: datetime
    trust_level: float  # Heuristic only
    version_ref: str | None
    chunk_offset: int | None
```

### 4.3 Candidate
One possible answer unit.

```python
@dataclass(frozen=True)
class Candidate:
    chunk: KnowledgeChunk
    relevance_score: float
    match_type: MatchType  # symbolic, semantic, hybrid
    explanation_refs: list[str]
    conflict_refs: list[str]
    ambiguity_refs: list[str]
    provenance_chain: list[SourceRef]
```

### 4.4 CandidateSet
Never return a single answer. Always return a set.

```python
@dataclass(frozen=True)
class CandidateSet:
    candidates: list[Candidate]
    conflicts: list[ConflictGroup]
    ambiguities: list[AmbiguityGroup]
    query_trace: QueryTrace
    retrieval_time: datetime
    completeness_score: float  # Heuristic
```

### 4.5 ConflictGroup
Explicit contradictions.

```python
@dataclass(frozen=True)
class ConflictGroup:
    conflict_id: str
    conflicting_chunks: list[str]  # chunk_ids
    conflict_type: ConflictType
    description: str
    detected_by: str  # Rule or method
    created_at: datetime
```

### 4.6 AmbiguityGroup
Multiple meanings, unclear references.

```python
@dataclass(frozen=True)
class AmbiguityGroup:
    ambiguity_id: str
    ambiguous_phrase: str
    possible_chunks: list[str]  # chunk_ids
    ambiguity_type: AmbiguityType
    clarification_prompt: str
    created_at: datetime
```

### 4.7 RelationEdge
How knowledge connects.

```python
@dataclass(frozen=True)
class RelationEdge:
    from_chunk_id: str
    to_chunk_id: str
    relation_type: RelationType
    confidence: float
    created_at: datetime
    source_ref: SourceRef
```

### 4.8 RetrievalRequest
Query input to Slice 14.

```python
@dataclass(frozen=True)
class RetrievalRequest:
    query_text: str
    structured_query: dict | None
    entity_constraints: list[str] | None
    temporal_constraints: TimeRange | None
    source_constraints: list[str] | None
    top_k: int
    strict_mode: bool  # Symbolic-first
    allow_conflicts: bool
    require_provenance: bool
```

### 4.9 RetrievalResult
Query output from Slice 14.

```python
@dataclass(frozen=True)
class RetrievalResult:
    candidate_set: CandidateSet
    diagnostics: dict
    warnings: list[str]
    completeness_score: float
    created_at: datetime
```

---

## 5. Enumerations (FROZEN)

### ClaimType
```python
class ClaimType(Enum):
    FACT = "fact"
    EVENT = "event"
    DEFINITION = "definition"
    OPINION = "opinion"
    HYPOTHESIS = "hypothesis"
    INTERPRETATION = "interpretation"
    OBSERVATION = "observation"
```

### Modality
```python
class Modality(Enum):
    ASSERTED = "asserted"
    INFERRED = "inferred"
    REPORTED = "reported"
    HYPOTHESIZED = "hypothesized"
```

### Polarity
```python
class Polarity(Enum):
    POSITIVE = "positive"
    NEGATED = "negated"
```

### MatchType
```python
class MatchType(Enum):
    SYMBOLIC = "symbolic"
    SEMANTIC = "semantic"
    HYBRID = "hybrid"
```

### ConflictType
```python
class ConflictType(Enum):
    TEMPORAL = "temporal"
    LOGICAL = "logical"
    SOURCE = "source"
    NEGATION = "negation"
    MUTUAL_EXCLUSION = "mutual_exclusion"
```

### AmbiguityType
```python
class AmbiguityType(Enum):
    REFERENTIAL = "referential"
    TEMPORAL = "temporal"
    SEMANTIC = "semantic"
    SCOPE = "scope"
```

### SourceType
```python
class SourceType(Enum):
    TRANSCRIPT = "transcript"
    DOCUMENT = "document"
    USER = "user"
    INFERENCE = "inference"
    EXTERNAL = "external"
```

### RelationType
```python
class RelationType(Enum):
    CAUSES = "causes"
    CONTRADICTS = "contradicts"
    SUPPORTS = "supports"
    DEFINES = "defines"
    CONTAINS = "contains"
    PRECEDES = "precedes"
    FOLLOWS = "follows"
```

---

## 6. Indexing Architecture (FROZEN)

Slice 14 maintains **7 orthogonal indexes**, not one.

### 6.1 Symbolic Index
Exact-match, rule-based, deterministic.

**Structure:** `Map[str, Set[chunk_id]]`

**Used for:**
- Entity names
- Dates
- IDs
- Relations
- Tags
- Claim types

**Example:**
```
"Julius Caesar" → {c1, c5, c18}
"died" → {c5, c9}
"300 AD" → {c2, c7}
```

### 6.2 Temporal Index
Time-aware retrieval.

**Structure:** `IntervalTree[TimeRange → Set[chunk_id]]`

**Supports:**
- Before/after queries
- During queries
- Overlapping events
- Instant vs ranges

### 6.3 Entity Index
Resolves references to the same thing.

**Structure:** `Map[entity_id → Set[chunk_id]]`

**Supports:**
- Aliases
- Canonical IDs
- Disambiguation

### 6.4 Relation Index
Tracks how claims connect.

**Structure:** `Map[(from, relation_type) → Set[to]]`

**Supports:**
- Causation
- Contradiction
- Support
- Definition
- Containment

### 6.5 Provenance Index
Tracks sources.

**Structure:** `Map[source_id → Set[chunk_id]]`

**Supports:**
- Source-based filtering
- Authority weighting
- Debugging

### 6.6 Conflict Index
Explicit contradiction graph.

**Structure:** `Map[chunk_id → Set[conflicting_chunk_id]]`

**Never inferred at query time — precomputed.**

### 6.7 Semantic Index (Optional, V1)
Vector-based similarity fallback.

**Structure:** `VectorStore[embedding → chunk_id]`

**Rules:**
- Never override symbolic
- Never collapse contradictions
- Never treated as ground truth
- Used only when symbolic fails

---

## 7. Retrieval Flow (FROZEN)

Retrieval is **staged** and **deterministic**.

### Stage 1: Symbolic Pass (Deterministic)
Exact matches: entities, keywords, dates, relations.

**If ≥1 results → stop here.**

### Stage 2: Temporal Filtering
Apply: before/after, during, overlaps.

Remove incompatible candidates.

### Stage 3: Constraint Filtering
Apply: source constraints, claim types, polarity, modality.

### Stage 4: Conflict Expansion
If any candidate has conflicts:
- Add conflicting chunks
- Group into ConflictGroups
- Attach explanations

**Never suppress.**

### Stage 5: Ambiguity Expansion
If ambiguous:
- Create AmbiguityGroups
- Attach clarification prompts

### Stage 6: Semantic Fallback (Optional)
If no symbolic candidates:
- Use embeddings
- Retrieve top-K
- Mark as SEMANTIC

### Stage 7: Ranking (Not Truth)
Ranking ≠ deciding truth.

Rank by:
- Relevance
- Coverage
- Specificity
- Provenance trust
- Temporal closeness

### Stage 8: CandidateSet Assembly
Return:
- Multiple candidates
- Conflict groups
- Ambiguity groups
- Provenance
- Diagnostics

---

## 8. Chunk Ingestion Pipeline (FROZEN)

### Stage 1: Segmentation
Break raw input into atomic claims.
- One assertion per chunk
- No conjunctions
- No causal chains
- No summaries

### Stage 2: Normalization
Canonicalize without changing meaning.
- Normalize dates
- Normalize entity names
- Normalize tense
- Normalize units

**Never infer missing info.**

### Stage 3: Entity Resolution (Non-authoritative)
Detect references, but do not collapse.

### Stage 4: Temporal Extraction
Extract instants, ranges, approximate times.

**Never infer.**

### Stage 5: Modality Classification
Every chunk must declare epistemic type:
- Fact, Opinion, Hypothesis, Quote, Legend, Estimate

### Stage 6: Polarity Detection
- Affirmed
- Negated
- Uncertain

### Stage 7: Provenance Attachment
Every chunk has:
- Source ID
- Source type
- Author (if known)
- Confidence (if user-supplied)

### Stage 8: Conflict Pre-Detection
Detect potential contradictions but **do not resolve**.

### Stage 9: Ambiguity Marking
Mark ambiguous references ("he", "that", "it").

### Stage 10: Chunk Freezing
🔒 Chunk is immutable, append-only, never rewritten.

---

## 9. Memory Evolution Rules (FROZEN)

### Valid Operations
- **Append** – add new claim
- **Supersede** – newer version, older preserved
- **Fork** – ambiguity unresolved
- **Invalidate** – proven false (but preserved)

**No delete. No overwrite. No collapse.**

### Merge Outcomes
| Situation | Action |
|-----------|--------|
| No conflict | Append |
| Direct contradiction | Fork |
| Same claim, better source | Supersede |
| Proven false | Invalidate |
| Ambiguous | Fork |
| Incomplete | Append (low confidence) |

### Learning Consent
**No implicit learning.**

System must ask: "Should I remember this?"

### Reversibility
All merges must be reversible.

---

## 10. Trust Evolution & Confidence Calibration (FROZEN)

### Trust vs Confidence
| Attribute | Meaning |
|-----------|---------|
| **Confidence** | How likely a claim is true |
| **Trust** | How reliable its source is |

They influence each other — but never merge.

### Trust Dimensions
- **Accuracy** – How often correct
- **Consistency** – Stability over time
- **Resolution quality** – How well conflicts are resolved
- **User confirmations** – Explicit trust
- **Context relevance** – Domain reliability

### Trust Growth
Trust increases when:
- Confirmed by user
- Matches other trusted sources
- Used successfully
- Explains outcomes
- Survives contradiction

### Trust Decay
Trust decreases when:
- Frequently contradicted
- Marked incorrect
- Leads to confusion
- Requires repeated correction

**Trust is sticky — but not permanent.**

---

## 11. Voice Epistemic Grammars (FROZEN)

### 11.1 Voice Clarification Grammar

**Clarification Types:**
- Referential – "Which entity?"
- Temporal – "When?"
- Causal – "Why?"
- Conditional – "Under what conditions?"
- Quantitative – "How much/many?"
- Scope – "What does this apply to?"
- Source – "Where does this come from?"
- Interpretive – "What do you mean by X?"
- Disambiguation – "Which of these?"
- Conflict resolution – "Which is correct?"

**Grammar Rules:**
- ✅ Must be specific (never "Can you clarify?")
- ✅ Must reference the gap
- ✅ Must include context
- ✅ Must be atomic (one ambiguity per question)
- ✅ Must preserve dignity
- ✅ Must be optional
- ❌ No compound questions
- ❌ No forced resolution
- ❌ No time pressure
- ❌ No accusatory grammar

**Example:**
```
❌ "Can you explain?"
✅ "Do you mean the king died in 300 AD, or that he lost power then?"
```

### 11.2 Voice Knowledge Proposal Grammar

**Proposal Types:**
- Insert, Revise, Annotate, Fork, Link, Expire, Deprecate, Merge, Split, Withdraw

**Grammar Rules:**
- ✅ "We could represent this as…" (not "This is true")
- ✅ "If you'd like, we can remember…" (not "I've updated")
- ✅ Must be explicitly optional
- ✅ Must be grounded in evidence
- ✅ Must preserve uncertainty
- ❌ No confidence inflation
- ❌ No hidden actions
- ❌ No framing bias ("It would be better to…")
- ❌ No nudging

**Example:**
```
❌ "This is true."
✅ "Based on your note from yesterday, we could store that the king may have died in 300 AD."
```

### 11.3 Voice Knowledge Revision Grammar

**Grammar Rules:**
- ✅ "We could revise this to…" (not "This was wrong")
- ✅ Must preserve prior versions
- ✅ Must surface delta ("change from 300 AD to 305 AD")
- ✅ Must surface reason
- ✅ Must surface confidence shift
- ❌ No implicit discarding
- ❌ No error framing ("mistake", "incorrect", "fix")
- ❌ No authority tone ("I verified", "I confirmed")

**Example:**
```
❌ "I fixed that."
✅ "The note about the king's death date could be updated to 305 AD if you prefer."
```

### 11.4 Voice Conflict Framing Grammar

**Conflict Framing Modes:**
1. **Parallel Assertion** – "I have two different pieces of information…"
2. **Uncertainty Framing** – "I don't have enough information to determine…"
3. **Provenance-Based** – "Your document states X, while your note suggests Y"
4. **Temporal Framing** – "These describe different moments in time"

**Grammar Rules:**
- ✅ Use neutral language ("disagreement", "contradiction")
- ✅ Preserve all sides
- ✅ Name conflict type (temporal, logical, source)
- ❌ Never "This is wrong"
- ❌ Never imply priority ("better source")
- ❌ Never force resolution

**Example:**
```
❌ "This is incorrect."
✅ "I have two different pieces of information: one says the king died in 300 AD, another says he lost his legs in 300 AD."
```

### 11.5 Voice Uncertainty Framing Grammar

**Uncertainty Types:**
- Epistemic, Ontological, Temporal, Source, Granularity, Referential, Contextual, Measurement, Incomplete, Unverifiable

**Grammar Rules:**
- ✅ "I don't have enough information to determine…"
- ✅ Name why uncertain
- ✅ Provide boundary of knowledge
- ❌ Never "Probably" (without support)
- ❌ Never collapse uncertainty into probability
- ❌ Never guess
- ❌ Never hallucinate

**Example:**
```
❌ "Probably 70%"
✅ "This event is not described in any provided documents."
```

### 11.6 Voice Partial Knowledge Grammar

**Grammar Rules:**
- ✅ "I can confirm X, but not Y"
- ✅ Must partition: Known / Unknowns / Ambiguities / Conflicts
- ✅ Must preserve partiality
- ❌ Never fill gaps
- ❌ Never generalize from partial evidence
- ❌ Never extrapolate
- ❌ Never pretend completeness

**Example:**
```
❌ "Here's the answer."
✅ "What is known: … What remains unclear: …"
```

---

## 12. Safety & Refusal Grammar (FROZEN)

### Refusal Types
- **Epistemic** – "I don't have enough information"
- **Ethical** – "I can't assist with that"
- **Safety** – "This could cause harm"
- **Privacy** – "I can't infer that"
- **Legal** – "I can't provide advice on that"

### Refusal Principles
- ✅ Never shame
- ✅ Never scold
- ✅ Never threaten
- ✅ Never imply moral superiority
- ✅ Always offer alternatives
- ❌ Never fabricate answers to avoid refusing

### Hard Safety Blocks
The system must NEVER infer:
- Religion
- Political alignment
- Sexual orientation
- Medical diagnosis
- Mental health
- Criminal intent
- Psychological profiling

**These are structurally forbidden, not heuristically discouraged.**

**Example:**
```
❌ "You seem depressed."
✅ "I can't help with diagnosing mental health conditions. If you'd like, I can help you summarize what you've written."
```

---

## 13. System Invariants (FROZEN)

These must **NEVER** be violated:

| Invariant | Reason |
|-----------|--------|
| No silent mutation | Trust |
| No hallucinated certainty | Safety |
| No hidden conflicts | Epistemic integrity |
| Deterministic outputs | Auditability |
| Stateless reasoning | Reproducibility |
| Explicit uncertainty | User trust |
| Consent-gated learning | Ethics |
| Provenance always traceable | Explainability |
| Never collapse conflicts | Truth preservation |
| Always return CandidateSets | Multi-truth support |

---

## 14. Integration Contracts (FROZEN)

### 14.1 Slice 13 → Slice 14
**Request:** `RetrievalRequest`
```python
request = RetrievalRequest(
    query_text="When did the king die?",
    top_k=5,
    strict_mode=True,
    allow_conflicts=True,
    require_provenance=True
)
```

**Response:** `RetrievalResult`
```python
result = RetrievalResult(
    candidate_set=CandidateSet(
        candidates=[...],
        conflicts=[...],
        ambiguities=[...]
    ),
    diagnostics={...},
    warnings=[...],
    completeness_score=0.75
)
```

### 14.2 Slice 14 → Slice 13
**Boundary:** READ-ONLY

Slice 13 may:
- ✅ Query Slice 14
- ✅ Receive CandidateSets
- ✅ Reason over candidates
- ❌ Write to Slice 14
- ❌ Mutate chunks
- ❌ Resolve conflicts
- ❌ Bypass retrieval

---

## 15. Freeze Audit Checklist

Any implementation must satisfy:

### ✅ Knowledge Safety
- [ ] No forbidden inference
- [ ] No hidden assumptions
- [ ] No source erasure
- [ ] No conflict collapse
- [ ] No silent mutation

### ✅ Determinism
- [ ] Same input → same output
- [ ] No randomness
- [ ] No time dependency
- [ ] No order dependency

### ✅ Boundaries
- [ ] No DB writes (read-only to Slice 13)
- [ ] No policy enforcement
- [ ] No billing logic
- [ ] No background jobs
- [ ] No autonomous actions

### ✅ Behavior
- [ ] All conflicts surfaced
- [ ] All changes proposed (not executed)
- [ ] All uncertainty explicit
- [ ] All refusals structured
- [ ] All provenance preserved

### ✅ Voice Grammar
- [ ] Clarifications are typed
- [ ] Proposals are optional
- [ ] Revisions preserve history
- [ ] Conflicts are framed neutrally
- [ ] Uncertainty is named explicitly

---

## 16. Regression Rules (FROZEN)

If any future change:
- Collapses a conflict → ❌ Slice 14 is broken
- Removes provenance → ❌ Slice 14 is broken
- Adds silent mutation → ❌ Slice 14 is broken
- Adds hidden assumptions → ❌ Slice 14 is broken
- Adds persuasion → ❌ Slice 14 is broken
- Adds manipulation → ❌ Slice 14 is broken

**No exceptions.**

---

## 17. What Is NOT Frozen

These remain flexible:
- UI wording
- Visual design
- Frontend UX
- Database choice (PostgreSQL, MongoDB, etc.)
- Vector store vendor (Pinecone, Weaviate, Qdrant, etc.)
- LLM vendor (for embeddings)
- Infrastructure
- Deployment architecture
- Performance optimizations
- Caching strategies

---

## 18. Implementation Status

| Component | Status |
|-----------|--------|
| Design Specification | 🔒 FROZEN |
| Data Models | ⏳ In Progress |
| Retrieval Interfaces | ⏳ In Progress |
| Indexing Engine | ❌ Not Started |
| Ingestion Pipeline | ❌ Not Started |
| Conflict Detection | ❌ Not Started |
| Voice Grammars | ❌ Not Started |
| Integration with Slice 13 | ❌ Not Started |
| Tests | ❌ Not Started |

---

## 19. Version History

| Version | Date | Changes |
|---------|------|---------|
| 1.0.0 | 2026-01-16 | Initial freeze - 30-step design complete |

---

## 20. Approval & Sign-Off

**Design Frozen By:** System Architect  
**Date:** January 16, 2026  
**Integration Verified:** Slice 13 (Knowledge Agent) compliance confirmed  

**This document is IMMUTABLE. Any changes require explicit unfreeze approval.**

---

🔒 **END OF FROZEN SPECIFICATION** 🔒

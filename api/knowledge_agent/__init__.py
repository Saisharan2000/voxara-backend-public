"""
Slice 13 — Knowledge Agent Package

Public API for knowledge reasoning and learning.

This is the ONLY module external slices should import from.
"""

# Public interface
from .interface import (
    AmbiguityResolver,
    ConflictDetector,
    ExplanationGenerator,
    KnowledgeAgent,
    ReasoningEngine,
    SafetyGuard,
)

# Public models
from .models import (
    AmbiguityNode,
    AmbiguitySignal,
    AmbiguityType,
    CertaintyLabel,
    ClarificationPrompt,
    ConflictNode,
    ConflictReport,
    ConflictScope,
    ConflictSeverity,
    ConflictStatus,
    ConflictType,
    DetectionSource,
    Explanation,
    KnowledgeContext,
    KnowledgeError,
    KnowledgeErrorType,
    KnowledgeNode,
    KnowledgeNodeType,
    KnowledgeQuery,
    KnowledgeResponse,
    MemoryProposal,
    MemoryProposalResult,
    Modality,
    Polarity,
    ProposedFact,
    ReasoningStep,
    ReasoningTrace,
    ResolutionMethod,
    SourceRef,
    SourceType,
    TimeRange,
    VerificationMethod,
)

# Public implementation
from .agent import KnowledgeAgentImpl

__all__ = [
    # Interfaces
    "KnowledgeAgent",
    "ConflictDetector",
    "AmbiguityResolver",
    "ReasoningEngine",
    "ExplanationGenerator",
    "SafetyGuard",
    # Models
    "KnowledgeNode",
    "KnowledgeNodeType",
    "ConflictNode",
    "ConflictType",
    "ConflictScope",
    "ConflictSeverity",
    "ConflictStatus",
    "AmbiguityNode",
    "AmbiguityType",
    "AmbiguitySignal",
    "KnowledgeQuery",
    "KnowledgeResponse",
    "KnowledgeContext",
    "ConflictReport",
    "ClarificationPrompt",
    "MemoryProposal",
    "MemoryProposalResult",
    "ProposedFact",
    "ReasoningTrace",
    "ReasoningStep",
    "Explanation",
    "SourceRef",
    "SourceType",
    "TimeRange",
    "CertaintyLabel",
    "Polarity",
    "Modality",
    "VerificationMethod",
    "DetectionSource",
    "ResolutionMethod",
    "KnowledgeError",
    "KnowledgeErrorType",
    # Implementation
    "KnowledgeAgentImpl",
]

# Slice metadata
SLICE13_VERSION = "1.0.0"
SLICE13_FROZEN = True

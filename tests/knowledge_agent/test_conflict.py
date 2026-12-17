import pytest
pytestmark = pytest.mark.skip(reason="api.knowledge_agent deleted in Phase 0.4a — canonical is api.services.knowledge_agent")

"""
Slice 13 â€” Conflict Detection Tests

Verifies conflict detection finds contradictions.
"""

import pytest
from datetime import datetime

from api.knowledge_agent.conflict import ConflictDetectorImpl
from api.knowledge_agent.models import (
    CertaintyLabel,
    ConflictSeverity,
    ConflictType,
    KnowledgeContext,
    KnowledgeNode,
    KnowledgeNodeType,
    Modality,
    Polarity,
    SourceType,
)


class TestConflictDetection:
    """Test conflict detection algorithms."""
    
    @pytest.fixture
    def detector(self):
        """Create conflict detector with empty store."""
        return ConflictDetectorImpl({})
    
    def test_detects_negation_conflict(self, detector):
        """CONSTRAINT: Must detect negation conflicts."""
        node1 = KnowledgeNode(
            id="node1",
            type=KnowledgeNodeType.FACT,
            content="King is alive",
            normalized="king alive",
            confidence=0.8,
            polarity=Polarity.POSITIVE,
            source_type=SourceType.TRANSCRIPT,
        )
        
        node2 = KnowledgeNode(
            id="node2",
            type=KnowledgeNodeType.FACT,
            content="King is not alive",
            normalized="king alive",
            confidence=0.7,
            polarity=Polarity.NEGATIVE,
            source_type=SourceType.DOCUMENT,
        )
        
        detector._knowledge_store = {"node1": node1, "node2": node2}
        
        context = KnowledgeContext(
            transcript_ids=[],
            document_ids=[],
        )
        
        report = detector.detect(["node1", "node2"], context)
        
        assert len(report.conflicts) == 1
        assert report.conflicts[0].conflict_type == ConflictType.NEGATION
        assert report.severity == ConflictSeverity.HIGH
    
    def test_detects_mutual_exclusion(self, detector):
        """CONSTRAINT: Must detect mutual exclusion conflicts."""
        node1 = KnowledgeNode(
            id="node1",
            type=KnowledgeNodeType.EVENT,
            content="King died in battle",
            normalized="king died",
            confidence=0.9,
            source_type=SourceType.TRANSCRIPT,
        )
        
        node2 = KnowledgeNode(
            id="node2",
            type=KnowledgeNodeType.EVENT,
            content="King is alive and well",
            normalized="king alive",
            confidence=0.8,
            source_type=SourceType.DOCUMENT,
        )
        
        detector._knowledge_store = {"node1": node1, "node2": node2}
        
        context = KnowledgeContext(
            transcript_ids=[],
            document_ids=[],
        )
        
        report = detector.detect(["node1", "node2"], context)
        
        assert len(report.conflicts) == 1
        assert report.conflicts[0].conflict_type == ConflictType.MUTUAL_EXCLUSION
        assert report.severity == ConflictSeverity.CRITICAL
    
    def test_detects_temporal_conflict(self, detector):
        """CONSTRAINT: Must detect temporal conflicts."""
        time = datetime(300, 1, 1)
        
        node1 = KnowledgeNode(
            id="node1",
            type=KnowledgeNodeType.EVENT,
            content="King died in 300 AD",
            normalized="king died",
            confidence=0.8,
            source_type=SourceType.TRANSCRIPT,
            start_time=time,
        )
        
        node2 = KnowledgeNode(
            id="node2",
            type=KnowledgeNodeType.EVENT,
            content="King lost legs in 300 AD",
            normalized="king lost legs",
            confidence=0.9,
            source_type=SourceType.DOCUMENT,
            start_time=time,
        )
        
        detector._knowledge_store = {"node1": node1, "node2": node2}
        
        context = KnowledgeContext(
            transcript_ids=[],
            document_ids=[],
        )
        
        report = detector.detect(["node1", "node2"], context)
        
        assert len(report.conflicts) >= 1
        conflicts_of_type = [c for c in report.conflicts if c.conflict_type == ConflictType.OVERLAPPING_EVENTS]
        assert len(conflicts_of_type) == 1
    
    def test_detects_source_conflict(self, detector):
        """CONSTRAINT: Must detect source credibility conflicts."""
        node1 = KnowledgeNode(
            id="node1",
            type=KnowledgeNodeType.FACT,
            content="Historical event",
            normalized="historical event",
            confidence=0.9,
            source_type=SourceType.DOCUMENT,
        )
        
        node2 = KnowledgeNode(
            id="node2",
            type=KnowledgeNodeType.FACT,
            content="Historical event",
            normalized="historical event",
            confidence=0.5,
            source_type=SourceType.TRANSCRIPT,
        )
        
        detector._knowledge_store = {"node1": node1, "node2": node2}
        
        context = KnowledgeContext(
            transcript_ids=[],
            document_ids=[],
        )
        
        report = detector.detect(["node1", "node2"], context)
        
        assert len(report.conflicts) == 1
        assert report.conflicts[0].conflict_type == ConflictType.SOURCE_CREDIBILITY
    
    def test_no_conflict_for_compatible_facts(self, detector):
        """CONSTRAINT: Must not create false conflicts."""
        node1 = KnowledgeNode(
            id="node1",
            type=KnowledgeNodeType.FACT,
            content="King ruled in 300 AD",
            normalized="king ruled 300",
            confidence=0.8,
            source_type=SourceType.TRANSCRIPT,
        )
        
        node2 = KnowledgeNode(
            id="node2",
            type=KnowledgeNodeType.FACT,
            content="King had a son",
            normalized="king son",
            confidence=0.7,
            source_type=SourceType.DOCUMENT,
        )
        
        detector._knowledge_store = {"node1": node1, "node2": node2}
        
        context = KnowledgeContext(
            transcript_ids=[],
            document_ids=[],
        )
        
        report = detector.detect(["node1", "node2"], context)
        
        assert len(report.conflicts) == 0
        assert report.severity == ConflictSeverity.LOW


class TestDesignConstraintsConflict:
    """Test conflict detection design constraints."""
    
    def test_never_hides_conflicts(self):
        """CONSTRAINT: Never hide conflicts."""
        detector = ConflictDetectorImpl({})
        
        node1 = KnowledgeNode(
            id="node1",
            type=KnowledgeNodeType.FACT,
            content="X is true",
            normalized="x true",
            confidence=0.9,
            polarity=Polarity.POSITIVE,
            source_type=SourceType.TRANSCRIPT,
        )
        
        node2 = KnowledgeNode(
            id="node2",
            type=KnowledgeNodeType.FACT,
            content="X is false",
            normalized="x true",
            confidence=0.8,
            polarity=Polarity.NEGATIVE,
            source_type=SourceType.DOCUMENT,
        )
        
        detector._knowledge_store = {"node1": node1, "node2": node2}
        
        context = KnowledgeContext(transcript_ids=[], document_ids=[])
        report = detector.detect(["node1", "node2"], context)
        
        # Must surface the conflict
        assert len(report.conflicts) > 0
    
    def test_conflict_preserves_both_claims(self):
        """CONSTRAINT: Preserve both conflicting claims."""
        detector = ConflictDetectorImpl({})
        
        node1 = KnowledgeNode(
            id="node1",
            type=KnowledgeNodeType.FACT,
            content="King died in 300 AD",
            normalized="king died 300",
            confidence=0.8,
            source_type=SourceType.TRANSCRIPT,
        )
        
        node2 = KnowledgeNode(
            id="node2",
            type=KnowledgeNodeType.FACT,
            content="King died in 305 AD",
            normalized="king died 305",
            confidence=0.9,
            source_type=SourceType.DOCUMENT,
        )
        
        detector._knowledge_store = {"node1": node1, "node2": node2}
        
        context = KnowledgeContext(transcript_ids=[], document_ids=[])
        report = detector.detect(["node1", "node2"], context)
        
        # Both nodes still exist
        assert "node1" in detector._knowledge_store
        assert "node2" in detector._knowledge_store
        
        # Conflict references both
        if report.conflicts:
            conflict = report.conflicts[0]
            assert len(conflict.node_ids) == 2

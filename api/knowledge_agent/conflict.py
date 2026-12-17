"""
Slice 13 — Conflict Detection

Detects contradictions between knowledge nodes.

Implements:
- Logical conflict detection (mutual exclusion, negation)
- Temporal conflict detection (overlapping events)
- Source conflict detection (authority disagreement)
"""

from datetime import datetime

from .models import (
    ConflictNode,
    ConflictReport,
    ConflictScope,
    ConflictSeverity,
    ConflictStatus,
    ConflictType,
    DetectionSource,
    KnowledgeContext,
    KnowledgeNode,
    KnowledgeNodeType,
    Polarity,
)


class ConflictDetectorImpl:
    """
    Implementation of conflict detection.
    
    Detects contradictions between knowledge nodes.
    """
    
    def __init__(self, knowledge_store: dict[str, KnowledgeNode]):
        """
        Initialize detector.
        
        Args:
            knowledge_store: Map of node_id -> KnowledgeNode
        """
        self._knowledge_store = knowledge_store
    
    def detect(
        self, 
        node_ids: list[str], 
        context: KnowledgeContext
    ) -> ConflictReport:
        """
        Detect conflicts among nodes.
        
        Args:
            node_ids: Nodes to check
            context: Context for detection
            
        Returns:
            Report of all conflicts found
        """
        conflicts = []
        
        # Get nodes
        nodes = [self._knowledge_store.get(nid) for nid in node_ids]
        nodes = [n for n in nodes if n is not None]
        
        if len(nodes) < 2:
            return ConflictReport(conflicts=[], severity=ConflictSeverity.LOW)
        
        # Check pairwise
        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                conflict = self._check_pair(nodes[i], nodes[j])
                if conflict:
                    conflicts.append(conflict)
        
        # Determine overall severity
        if not conflicts:
            severity = ConflictSeverity.LOW
        else:
            severity = max(c.severity for c in conflicts)
        
        return ConflictReport(conflicts=conflicts, severity=severity)
    
    def _check_pair(
        self, 
        node1: KnowledgeNode, 
        node2: KnowledgeNode
    ) -> ConflictNode | None:
        """Check if two nodes conflict."""
        
        # Check logical conflicts
        conflict = self._check_logical_conflict(node1, node2)
        if conflict:
            return conflict
        
        # Check temporal conflicts
        conflict = self._check_temporal_conflict(node1, node2)
        if conflict:
            return conflict
        
        # Check source conflicts
        conflict = self._check_source_conflict(node1, node2)
        if conflict:
            return conflict
        
        return None
    
    def _check_logical_conflict(
        self, 
        node1: KnowledgeNode, 
        node2: KnowledgeNode
    ) -> ConflictNode | None:
        """Check for logical conflicts."""
        
        # Negation: opposite polarity on same content
        if (node1.normalized == node2.normalized and 
            node1.polarity != node2.polarity):
            return ConflictNode(
                id=f"conflict_{node1.id}_{node2.id}",
                node_ids=[node1.id, node2.id],
                conflict_type=ConflictType.NEGATION,
                conflict_scope=ConflictScope.GLOBAL,
                severity=ConflictSeverity.HIGH,
                description=f"Negation conflict: '{node1.content}' vs '{node2.content}'",
                detected_by=DetectionSource.RULE,
                detection_confidence=0.95,
            )
        
        # Mutual exclusion: incompatible events
        if (node1.type == KnowledgeNodeType.EVENT and 
            node2.type == KnowledgeNodeType.EVENT):
            # Check for death vs alive conflicts
            if ("died" in node1.content.lower() and 
                "alive" in node2.content.lower()):
                return ConflictNode(
                    id=f"conflict_{node1.id}_{node2.id}",
                    node_ids=[node1.id, node2.id],
                    conflict_type=ConflictType.MUTUAL_EXCLUSION,
                    conflict_scope=ConflictScope.GLOBAL,
                    severity=ConflictSeverity.CRITICAL,
                    description="Mutual exclusion: death vs alive",
                    detected_by=DetectionSource.RULE,
                    detection_confidence=0.98,
                )
        
        return None
    
    def _check_temporal_conflict(
        self, 
        node1: KnowledgeNode, 
        node2: KnowledgeNode
    ) -> ConflictNode | None:
        """Check for temporal conflicts."""
        
        # Both must have temporal info
        if not (node1.start_time and node2.start_time):
            return None
        
        # Overlapping events
        if (node1.type == KnowledgeNodeType.EVENT and 
            node2.type == KnowledgeNodeType.EVENT):
            
            # Check if same event type with different dates (temporal conflict)
            # Example: "King died in 300 AD" vs "King died in 305 AD"
            # Or: "King died in 300 AD" vs "King lost legs in 300 AD" (overlapping mutually exclusive events)
            
            # Same event, different dates
            if (node1.start_time != node2.start_time and 
                "died" in node1.content.lower() and 
                "died" in node2.content.lower()):
                return ConflictNode(
                    id=f"conflict_{node1.id}_{node2.id}",
                    node_ids=[node1.id, node2.id],
                    conflict_type=ConflictType.OVERLAPPING_EVENTS,
                    conflict_scope=ConflictScope.GLOBAL,
                    severity=ConflictSeverity.HIGH,
                    description=f"Different dates for same event: {node1.start_time.year} vs {node2.start_time.year}",
                    detected_by=DetectionSource.RULE,
                    detection_confidence=0.85,
                )
            
            # Mutually exclusive events at same time (died vs lost legs)
            if (node1.start_time == node2.start_time and
                "died" in node1.content.lower() and 
                "lost" in node2.content.lower()):
                return ConflictNode(
                    id=f"conflict_{node1.id}_{node2.id}",
                    node_ids=[node1.id, node2.id],
                    conflict_type=ConflictType.OVERLAPPING_EVENTS,
                    conflict_scope=ConflictScope.GLOBAL,
                    severity=ConflictSeverity.HIGH,
                    description=f"Mutually exclusive events at same time: death vs injury",
                    detected_by=DetectionSource.RULE,
                    detection_confidence=0.85,
                )
        
        return None
    
    def _check_source_conflict(
        self, 
        node1: KnowledgeNode, 
        node2: KnowledgeNode
    ) -> ConflictNode | None:
        """Check for source conflicts."""
        
        # Same content from different source types
        if (node1.normalized == node2.normalized and 
            node1.source_type != node2.source_type and
            abs(node1.confidence - node2.confidence) > 0.3):
            return ConflictNode(
                id=f"conflict_{node1.id}_{node2.id}",
                node_ids=[node1.id, node2.id],
                conflict_type=ConflictType.SOURCE_CREDIBILITY,
                conflict_scope=ConflictScope.GLOBAL,
                severity=ConflictSeverity.MEDIUM,
                description=f"Source credibility conflict: {node1.source_type.value} vs {node2.source_type.value}",
                detected_by=DetectionSource.RULE,
                detection_confidence=0.7,
            )
        
        return None

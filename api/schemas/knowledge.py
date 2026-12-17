"""
Knowledge Node and Connection schemas for Track 9 Phase 9.2.

Provides Pydantic models for knowledge graph operations.
"""

from pydantic import BaseModel, Field, validator
from typing import Optional, List, Dict, Any
from uuid import UUID
from datetime import datetime


# ============================================================================
# ENUMS (Valid Values)
# ============================================================================

# Node types (from Track 9 spec)
VALID_NODE_TYPES = ['note', 'concept', 'question', 'insight', 'task', 'idea']

# Connection types (from Track 9 spec)
VALID_CONNECTION_TYPES = [
    'relates_to',
    'contradicts',
    'expands_on',
    'questions',
    'supports',
    'challenges'
]

# Created by values
VALID_CREATED_BY = ['user', 'system', 'ai']


# ============================================================================
# KNOWLEDGE NODE SCHEMAS
# ============================================================================

class KnowledgeNodeCreate(BaseModel):
    """Request body for creating a knowledge node."""
    title: Optional[str] = Field(
        None,
        max_length=200,
        description="Optional title for the node"
    )
    content: str = Field(
        min_length=1,
        max_length=5000,
        description="Main content of the knowledge node"
    )
    node_type: str = Field(
        description="Type of node: note, concept, question, insight, task, or idea"
    )
    source_transcript_id: Optional[UUID] = Field(
        None,
        description="ID of source transcript (if created from highlight)"
    )
    source_highlight_start: Optional[int] = Field(
        None,
        ge=0,
        description="Starting character offset in source transcript"
    )
    source_highlight_end: Optional[int] = Field(
        None,
        ge=0,
        description="Ending character offset in source transcript"
    )
    encrypted_content: Optional[str] = Field(
        None,
        description="Base64-encoded AES-256-GCM ciphertext (v1.1+ clipboard/share)"
    )
    encryption_iv: Optional[str] = Field(
        None,
        description="Base64-encoded 12-byte IV/nonce"
    )
    encryption_auth_tag: Optional[str] = Field(
        None,
        description="Base64-encoded 16-byte GCM auth tag"
    )
    encryption_key: Optional[str] = Field(
        None,
        description="Base64-encoded AES-256 key — used transiently server-side to decrypt + embed; never persisted (v1.1 clipboard/share parity with transcripts)"
    )
    encrypted_search_terms: Optional[str] = Field(None, description="Base64 AES-256-GCM encrypted search-terms blob")
    search_terms_iv: Optional[str] = Field(None, description="Base64 IV for encrypted search terms")
    search_terms_auth_tag: Optional[str] = Field(None, description="Base64 auth tag for encrypted search terms")

    @validator('node_type')
    def validate_node_type(cls, v):
        """Validate node_type is one of allowed values."""
        if v not in VALID_NODE_TYPES:
            raise ValueError(
                f"Invalid node_type '{v}'. Must be one of: {', '.join(VALID_NODE_TYPES)}"
            )
        return v
    
    @validator('source_highlight_end')
    def validate_highlight_range(cls, v, values):
        """Validate highlight range is valid."""
        if v is not None and 'source_highlight_start' in values:
            start = values['source_highlight_start']
            if start is not None and v <= start:
                raise ValueError("source_highlight_end must be greater than source_highlight_start")
        return v


class KnowledgeNodeUpdate(BaseModel):
    """Request body for updating a knowledge node."""
    title: Optional[str] = Field(None, max_length=200)
    content: Optional[str] = Field(None, min_length=1, max_length=5000)
    node_type: Optional[str] = None

    # v1.1 privacy: encrypted-node editing. When the node is encrypted, the client
    # re-encrypts the edited text and sends ciphertext + key here (content/title are
    # the '[encrypted]' placeholder). Server decrypts in memory only to re-embed, then
    # stores ciphertext — never plaintext. Mirrors KnowledgeNodeCreate.
    encrypted_content: Optional[str] = Field(None, description="Base64 AES-256-GCM ciphertext of the edited content")
    encryption_iv: Optional[str] = Field(None, description="Base64 12-byte IV/nonce")
    encryption_auth_tag: Optional[str] = Field(None, description="Base64 16-byte GCM auth tag")
    encryption_key: Optional[str] = Field(None, description="Base64 AES-256 key — used transiently to decrypt + re-embed; never persisted")
    encrypted_search_terms: Optional[str] = Field(None, description="Base64 AES-256-GCM encrypted search-terms blob")
    search_terms_iv: Optional[str] = Field(None, description="Base64 IV for encrypted search terms")
    search_terms_auth_tag: Optional[str] = Field(None, description="Base64 auth tag for encrypted search terms")

    @validator('node_type')
    def validate_node_type(cls, v):
        """Validate node_type if provided."""
        if v is not None and v not in VALID_NODE_TYPES:
            raise ValueError(
                f"Invalid node_type '{v}'. Must be one of: {', '.join(VALID_NODE_TYPES)}"
            )
        return v


class KnowledgeNodeResponse(BaseModel):
    """Response schema for a knowledge node."""
    id: UUID
    user_id: UUID
    title: Optional[str]
    content: str
    node_type: str
    source_transcript_id: Optional[UUID]
    source_highlight_start: Optional[int]
    source_highlight_end: Optional[int]
    encrypted_content: Optional[str] = None
    encryption_iv: Optional[str] = None
    encryption_auth_tag: Optional[str] = None
    is_encrypted: bool = False
    weather: Optional[str] = None  # scene weather copied from the source recording
    embedding: Optional[List[float]] = None  # 384 dimensions
    created_at: datetime
    updated_at: datetime
    is_deleted: bool
    version_number: Optional[int] = 1  # Current version
    
    @validator('embedding', pre=True)
    def parse_embedding(cls, v):
        """Parse embedding from pgvector string format to list."""
        if v is None:
            return None
        if isinstance(v, list):
            return v
        if isinstance(v, str):
            # Parse pgvector format: '[0.1,0.2,0.3]'
            import json
            try:
                return json.loads(v)
            except:
                # Try removing brackets and splitting
                v = v.strip('[]')
                return [float(x) for x in v.split(',')]
        return v
    
    class Config:
        from_attributes = True


class KnowledgeNodeListResponse(BaseModel):
    """Response schema for list of knowledge nodes."""
    nodes: List[KnowledgeNodeResponse]
    total: int
    limit: int
    offset: int


# ============================================================================
# KNOWLEDGE CONNECTION SCHEMAS
# ============================================================================

class KnowledgeConnectionCreate(BaseModel):
    """Request body for creating a knowledge connection."""
    from_node_id: UUID = Field(description="Source node ID")
    to_node_id: UUID = Field(description="Target node ID")
    connection_type: str = Field(
        description="Type of connection: relates_to, contradicts, expands_on, questions, supports, challenges"
    )
    strength: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="Connection strength (0.0-1.0)"
    )
    reasoning: Optional[str] = Field(
        None,
        max_length=500,
        description="Optional explanation for connection"
    )
    created_by: str = Field(
        default='user',
        description="Who created connection: user, system, or ai"
    )
    
    @validator('connection_type')
    def validate_connection_type(cls, v):
        """Validate connection_type is one of allowed values."""
        if v not in VALID_CONNECTION_TYPES:
            raise ValueError(
                f"Invalid connection_type '{v}'. Must be one of: {', '.join(VALID_CONNECTION_TYPES)}"
            )
        return v
    
    @validator('created_by')
    def validate_created_by(cls, v):
        """Validate created_by is one of allowed values."""
        if v not in VALID_CREATED_BY:
            raise ValueError(
                f"Invalid created_by '{v}'. Must be one of: {', '.join(VALID_CREATED_BY)}"
            )
        return v
    
    @validator('to_node_id')
    def validate_not_self_connection(cls, v, values):
        """Prevent self-connections."""
        if 'from_node_id' in values and v == values['from_node_id']:
            raise ValueError("Cannot create connection from node to itself")
        return v


class KnowledgeConnectionResponse(BaseModel):
    """Response schema for a knowledge connection."""
    id: UUID
    from_node_id: UUID
    to_node_id: UUID
    connection_type: str
    strength: float
    reasoning: Optional[str]
    created_by: str
    created_at: datetime
    is_deleted: bool
    
    class Config:
        from_attributes = True


class KnowledgeConnectionListResponse(BaseModel):
    """Response schema for list of connections."""
    connections: List[KnowledgeConnectionResponse]
    total: int


# ============================================================================
# GRAPH TRAVERSAL SCHEMAS
# ============================================================================

class GraphNodeResponse(BaseModel):
    """Response schema for a node in graph traversal."""
    id: UUID
    title: Optional[str]
    content: str
    node_type: str
    depth: int  # Distance from root node
    created_at: datetime
    # Encryption passthrough — mirrors KnowledgeNodeResponse so the graph screen
    # can decrypt node titles/content the same way NodeDetail does. Without these
    # the frontend decrypt guard never fires and renders the raw '[encrypted]'.
    is_encrypted: bool = False
    encrypted_content: Optional[str] = None
    encryption_iv: Optional[str] = None
    encryption_auth_tag: Optional[str] = None

    class Config:
        from_attributes = True


class GraphTraversalResponse(BaseModel):
    """Response schema for graph neighborhood query."""
    root_node_id: UUID
    max_depth: int
    nodes: List[GraphNodeResponse]
    connections: List[KnowledgeConnectionResponse]
    total_nodes: int
    total_connections: int


# ============================================================================
# VERSION HISTORY SCHEMAS
# ============================================================================

class KnowledgeNodeVersion(BaseModel):
    """Response schema for a node version (from knowledge_node_versions table)."""
    id: UUID
    node_id: UUID
    version_number: int
    content: str
    title: Optional[str]
    node_type: str
    edited_at: datetime
    edited_by: Optional[UUID]
    edit_reason: Optional[str]
    changes_summary: Optional[Dict[str, Any]]
    
    class Config:
        from_attributes = True


class VersionHistoryResponse(BaseModel):
    """Response schema for node version history."""
    node_id: UUID
    current_version: int
    versions: List[KnowledgeNodeVersion]
    total_versions: int

"""
Unified Search API Router

Provides unified search across transcripts and knowledge nodes with three modes:
- keyword: Fast full-text search (PostgreSQL tsvector)
- semantic: Conceptual search (pgvector cosine similarity)
- hybrid: Combined search (Reciprocal Rank Fusion algorithm)

Part of Track 9 Phase 9.3 - Knowledge Search Engine
"""

from fastapi import APIRouter, Query, Depends, HTTPException
from typing import List, Optional, Literal
from uuid import UUID
from pydantic import BaseModel, Field
from datetime import datetime
from enum import Enum
import logging

from api.services.search_engine import get_search_engine
from api.dependencies import get_current_user_id  # real auth — validates Bearer token
from core.database.async_utils import run_sync
from core.database.connection import get_supabase_client
from core.encryption import bytea_hex_to_b64

logger = logging.getLogger(__name__)


router = APIRouter(prefix="/search", tags=["search"])


async def _resolve_internal_user_id(client, auth_uid: UUID) -> str:
    """Resolve internal users.id from Supabase auth UID.

    get_current_user_id() returns the Supabase auth UID, but knowledge_nodes.user_id
    and transcripts.user_id are FKs to users.id (internal UUID).
    """
    uid_str = str(auth_uid)
    row = await run_sync(
        lambda: client.table('users')
        .select('id')
        .eq('supabase_user_id', uid_str)
        .limit(1)
        .execute()
    )
    if row.data:
        return row.data[0]['id']

    # Auto-sync: look up email from Supabase Auth and create the missing row
    logger.warning(f"users row missing for auth UID {uid_str}, auto-creating...")
    try:
        from auth.client import get_supabase_admin
        admin = get_supabase_admin()
        auth_user = admin.auth.admin.get_user_by_id(uid_str)
        email = auth_user.user.email if auth_user and auth_user.user else f"unknown-{uid_str}@placeholder"
        insert_result = await run_sync(
            lambda: admin.table('users').insert({
                'supabase_user_id': uid_str,
                'email': email,
                'is_active': True,
            }).execute()
        )
        if insert_result.data:
            logger.info(f"Auto-created users row for {uid_str}")
            return insert_result.data[0]['id']
    except Exception as e:
        if '23505' in str(e):
            retry = await run_sync(
                lambda: client.table('users')
                .select('id')
                .eq('supabase_user_id', uid_str)
                .limit(1)
                .execute()
            )
            if retry.data:
                return retry.data[0]['id']
            # Stale row: email exists with old supabase_user_id (re-registration).
            # Delete the orphaned row and create a fresh one so the new account
            # starts clean with no inherited data.
            if email:
                stale = await run_sync(
                    lambda: admin.table('users')
                    .select('id')
                    .eq('email', email)
                    .limit(1)
                    .execute()
                )
                if stale.data:
                    stale_id = stale.data[0]['id']
                    await run_sync(
                        lambda: admin.table('users')
                        .delete()
                        .eq('id', stale_id)
                        .execute()
                    )
                    logger.info(f"Deleted stale users row for {email} (old id={stale_id})")
                    fresh = await run_sync(
                        lambda: admin.table('users').insert({
                            'supabase_user_id': uid_str,
                            'email': email,
                            'is_active': True,
                        }).execute()
                    )
                    if fresh.data:
                        logger.info(f"Created fresh users row for re-registration {email} → {uid_str}")
                        return fresh.data[0]['id']
        logger.error(f"Failed to auto-create users row for {uid_str}: {e}")
    raise HTTPException(status_code=404, detail="User profile not found")


# ============================================================================
# ENUMS AND SCHEMAS
# ============================================================================

class SearchMode(str, Enum):
    """Search mode selection."""
    KEYWORD = "keyword"
    SEMANTIC = "semantic"
    HYBRID = "hybrid"


class SearchResultResponse(BaseModel):
    """Individual search result (server-scored knowledge nodes)."""
    id: UUID
    source_type: Literal["transcript", "knowledge_node"]
    content: str
    score: float = Field(ge=0.0, le=1.0, description="Relevance score")
    title: Optional[str] = Field(None, description="Title (knowledge nodes only)")
    node_type: Optional[str] = Field(None, description="Node type (knowledge nodes only)")
    created_at: datetime
    is_encrypted: bool = Field(False, description="Whether content is encrypted (frontend decrypts)")
    encrypted_search_terms: Optional[str] = Field(None, description="Base64-encoded encrypted search terms")
    search_terms_iv: Optional[str] = Field(None, description="Base64-encoded IV for search terms")
    search_terms_auth_tag: Optional[str] = Field(None, description="Base64-encoded auth tag for search terms")
    # Encrypted content payload so the client can decrypt previews in the results
    # list (previously only NodeDetail could decrypt — search rows showed a bare
    # "[encrypted]" placeholder).
    encrypted_content: Optional[str] = Field(None, description="Base64-encoded AES-256-GCM ciphertext of content")
    encryption_iv: Optional[str] = Field(None, description="Base64-encoded IV for content")
    encryption_auth_tag: Optional[str] = Field(None, description="Base64-encoded auth tag for content")

    class Config:
        from_attributes = True


class TranscriptCandidate(BaseModel):
    """Transcript metadata + encrypted search terms for client-side keyword matching."""
    id: UUID
    created_at: datetime
    audio_duration_seconds: Optional[int] = None
    language: str = "en"
    encrypted_search_terms: str = Field(description="Base64-encoded encrypted search terms")
    search_terms_iv: str = Field(description="Base64-encoded IV")
    search_terms_auth_tag: str = Field(description="Base64-encoded auth tag")


class TranscriptCandidatesResponse(BaseModel):
    """Paginated transcript candidates for client-side keyword matching."""
    items: List[TranscriptCandidate]
    total: int
    returned: int
    offset: int
    has_more: bool


class SearchResponse(BaseModel):
    """Search response with server results and transcript candidates."""
    results: List[SearchResultResponse]
    total: int
    query: str
    mode: SearchMode
    limit: int
    transcript_candidates: Optional[TranscriptCandidatesResponse] = Field(
        None, description="Transcript candidates for client-side keyword matching (keyword/hybrid only)"
    )

    class Config:
        from_attributes = True


# ============================================================================
# TRANSCRIPT CANDIDATES (client-side keyword matching)
# ============================================================================

async def _fetch_transcript_candidates(
    client, internal_user_id: str, offset: int, limit: int,
) -> TranscriptCandidatesResponse:
    """Fetch transcripts with encrypted search terms for client-side matching.

    Only returns transcripts that have non-null encrypted_search_terms
    (post-migration 045 records). Pre-migration transcripts are excluded.
    """
    # Count total transcripts with search terms
    count_result = await run_sync(
        lambda: client.table('transcripts')
        .select('id', count='exact')
        .eq('user_id', internal_user_id)
        .eq('is_deleted', False)
        .not_.is_('encrypted_search_terms', 'null')
        .execute()
    )
    total = count_result.count or 0

    # Fetch page of candidates
    result = await run_sync(
        lambda: client.table('transcripts')
        .select('id, created_at, audio_duration_seconds, language, encrypted_search_terms, search_terms_iv, search_terms_auth_tag')
        .eq('user_id', internal_user_id)
        .eq('is_deleted', False)
        .not_.is_('encrypted_search_terms', 'null')
        .order('created_at', desc=True)
        .range(offset, offset + limit - 1)
        .execute()
    )

    items = [
        TranscriptCandidate(
            id=UUID(row['id']),
            created_at=row['created_at'],
            audio_duration_seconds=row.get('audio_duration_seconds'),
            language=row.get('language', 'en'),
            encrypted_search_terms=bytea_hex_to_b64(row.get('encrypted_search_terms', '')),
            search_terms_iv=bytea_hex_to_b64(row.get('search_terms_iv', '')),
            search_terms_auth_tag=bytea_hex_to_b64(row.get('search_terms_auth_tag', '')),
        )
        for row in result.data
        if bytea_hex_to_b64(row.get('encrypted_search_terms', ''))
    ]

    return TranscriptCandidatesResponse(
        items=items,
        total=total,
        returned=len(items),
        offset=offset,
        has_more=(offset + limit) < total,
    )


# ============================================================================
# SEARCH ENDPOINT
# ============================================================================

@router.get("", response_model=SearchResponse)
async def unified_search(
    q: str = Query(
        min_length=1,
        max_length=500,
        description="Search query"
    ),
    mode: SearchMode = Query(
        default=SearchMode.HYBRID,
        description="Search mode: keyword (fast), semantic (conceptual), hybrid (best)"
    ),
    limit: int = Query(
        default=50,
        ge=1,
        le=100,
        description="Maximum number of results"
    ),
    similarity_threshold: float = Query(
        default=0.3,
        ge=0.0,
        le=1.0,
        description="Minimum similarity for semantic search (0.0-1.0)"
    ),
    transcript_offset: int = Query(
        default=0,
        ge=0,
        description="Pagination offset for transcript candidates"
    ),
    transcript_limit: int = Query(
        default=50,
        ge=1,
        le=200,
        description="Max transcript candidates for client-side keyword matching"
    ),
    user_id: UUID = Depends(get_current_user_id)
):
    """
    **Unified search across transcripts and knowledge nodes.**
    
    **Search Modes:**
    - `keyword`: Fast full-text search using PostgreSQL tsvector
      - Best for: Exact phrase matching, specific terms
      - Performance: <50ms (uses GIN indexes)
    
    - `semantic`: Conceptual search using pgvector embeddings
      - Best for: Finding related concepts, synonyms, contextual matches
      - Performance: <150ms (uses approximate nearest neighbor)
      - Example: "AI" matches "neural networks", "machine learning"
    
    - `hybrid`: Combined search using Reciprocal Rank Fusion (RRF)
      - Best for: General search, unknown query types
      - Performance: <200ms (combines both methods)
      - Proven to outperform individual methods in research
    
    **RRF Algorithm:**
    ```
    For each result appearing in keyword or semantic results:
      rrf_score = Σ(1 / (k + rank))
      where k=60 (standard constant), rank from each search mode
    
    Example: Result at rank 3 in keyword, rank 7 in semantic:
      rrf_score = 1/(60+3) + 1/(60+7) = 0.0159 + 0.0149 = 0.0308
    ```
    
    **Parameters:**
    - `q`: Search query (1-500 characters)
    - `mode`: Search mode (keyword|semantic|hybrid)
    - `limit`: Max results (1-100, default 50)
    - `similarity_threshold`: Minimum similarity for semantic (0.0-1.0, default 0.3)
    
    **Returns:**
    - Search results sorted by relevance
    - Each result includes: id, source_type, content, score, created_at
    - Knowledge nodes include: title, node_type
    """
    try:
        # Resolve internal user ID — knowledge_nodes.user_id and transcripts.user_id
        # are FKs to users.id, NOT the Supabase auth UID from get_current_user_id()
        client = get_supabase_client()
        internal_user_id = await _resolve_internal_user_id(client, user_id)
        resolved_uid = UUID(internal_user_id)

        search_engine = get_search_engine()

        # Execute search based on mode (knowledge nodes only — transcripts are
        # searched client-side via encrypted_search_terms decryption)
        if mode == SearchMode.KEYWORD:
            results = await search_engine.keyword_search(
                query=q,
                user_id=resolved_uid,
                limit=limit
            )

        elif mode == SearchMode.SEMANTIC:
            results = await search_engine.semantic_search(
                query=q,
                user_id=resolved_uid,
                limit=limit,
                similarity_threshold=similarity_threshold
            )

        elif mode == SearchMode.HYBRID:
            results = await search_engine.hybrid_search(
                query=q,
                user_id=resolved_uid,
                limit=limit
            )

        else:
            raise HTTPException(status_code=400, detail=f"Invalid search mode: {mode}")

        # Convert server results to response format (knowledge nodes only)
        search_results = [
            SearchResultResponse(
                id=UUID(r['id']),
                source_type=r['source_type'],
                content=r.get('content') or '',
                score=r['score'],
                title=r.get('title'),
                node_type=r.get('node_type'),
                created_at=datetime.fromisoformat(r['created_at']) if isinstance(r['created_at'], str) else r['created_at'],
                is_encrypted=r.get('is_encrypted', False),
                encrypted_search_terms=bytea_hex_to_b64(r.get('encrypted_search_terms', '')) or None,
                search_terms_iv=bytea_hex_to_b64(r.get('search_terms_iv', '')) or None,
                search_terms_auth_tag=bytea_hex_to_b64(r.get('search_terms_auth_tag', '')) or None,
                encrypted_content=bytea_hex_to_b64(r.get('encrypted_content', '')) or None,
                encryption_iv=bytea_hex_to_b64(r.get('encrypted_iv', '')) or None,
                encryption_auth_tag=bytea_hex_to_b64(r.get('encrypted_auth_tag', '')) or None,
            )
            for r in results
        ]

        # Fetch transcript candidates for client-side keyword matching
        # (keyword and hybrid modes only — semantic mode has no use for keyword terms)
        tc_response = None
        if mode in (SearchMode.KEYWORD, SearchMode.HYBRID):
            tc_response = await _fetch_transcript_candidates(
                client, internal_user_id, transcript_offset, transcript_limit,
            )

        return SearchResponse(
            results=search_results,
            total=len(search_results),
            query=q,
            mode=mode,
            limit=limit,
            transcript_candidates=tc_response,
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Search failed: {str(e)}")


@router.get("/health")
async def search_health():
    """
    Health check for search service.
    
    Returns embedding service status and search engine readiness.
    """
    try:
        search_engine = get_search_engine()
        
        # Test embedding service
        test_embedding = search_engine.embedding_service.generate_embedding("test")
        
        return {
            "status": "healthy",
            "embedding_service": "ready",
            "embedding_dimension": len(test_embedding),
            "search_modes": ["keyword", "semantic", "hybrid"],
            "rrf_constant": search_engine.RRF_K
        }
    
    except Exception as e:
        return {
            "status": "unhealthy",
            "error": str(e)
        }

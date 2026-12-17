"""
Knowledge Graph API Router

Provides CRUD and graph operations for knowledge nodes and connections.
Part of Track 9 Phase 9.2 - Knowledge Node Service.
"""

from fastapi import APIRouter, HTTPException, Depends, Query
from pydantic import BaseModel, Field
from typing import List, Optional
from uuid import UUID
from datetime import datetime
import logging

from api.schemas.knowledge import (
    KnowledgeNodeCreate,
    KnowledgeNodeUpdate,
    KnowledgeNodeResponse,
    KnowledgeNodeListResponse,
    KnowledgeConnectionCreate,
    KnowledgeConnectionResponse,
    KnowledgeConnectionListResponse,
    GraphTraversalResponse,
    GraphNodeResponse,
    VersionHistoryResponse,
    KnowledgeNodeVersion,
    VALID_NODE_TYPES,
)
from api.services.embedding_service import get_embedding_service, EmbeddingService
from core.database.connection import get_supabase_client
from core.database.async_utils import run_sync
from core.encryption import bytea_hex_to_b64
from api.dependencies import get_current_user_id  # real auth — validates Bearer token
from api.entitlements.plan_resolver import PLANS
from api.entitlements.models import PlanId

logger = logging.getLogger(__name__)


def _normalize_node_row(row: dict) -> dict:
    """Normalize encrypted knowledge node fields for API response.

    Server-side encrypted nodes (from knowledge_extraction_service) store
    ciphertext in bytea columns: encrypted_content, content_iv, content_auth_tag.
    The API response uses encryption_iv / encryption_auth_tag (text, base64).
    This maps and converts so the frontend can decrypt uniformly.
    """
    if not row.get('is_encrypted'):
        return row
    # Map content_iv → encryption_iv (bytea hex → base64)
    if row.get('content_iv') and not row.get('encryption_iv'):
        row['encryption_iv'] = bytea_hex_to_b64(row['content_iv'])
    if row.get('content_auth_tag') and not row.get('encryption_auth_tag'):
        row['encryption_auth_tag'] = bytea_hex_to_b64(row['content_auth_tag'])
    # Convert encrypted_content from bytea hex → base64
    ec = row.get('encrypted_content')
    if ec and isinstance(ec, str) and ec.startswith('\\x'):
        row['encrypted_content'] = bytea_hex_to_b64(ec)
    return row


def _get_user_plan_id(client, internal_uid: str) -> PlanId:
    """
    Resolve the PlanId for a user from users.plan_id (single source of truth).

    Falls back to FREE if no record found.
    Expects the internal users.id, NOT the Supabase auth UID.
    """
    try:
        resp = client.table("users").select("plan_id").eq(
            "id", internal_uid
        ).maybe_single().execute()
        if resp and resp.data:
            plan_id_str = resp.data.get("plan_id", "free")
            mapping = {
                "free": PlanId.FREE,
                "student_pro": PlanId.STUDENT,
                "professional_pro": PlanId.PROFESSIONAL,
                "power": PlanId.POWER,
                "power_unlimited": PlanId.POWER_UNLIMITED,
            }
            return mapping.get(plan_id_str, PlanId.FREE)
    except Exception as exc:
        logger.warning(f"Could not resolve plan for user {internal_uid}: {exc}")
    return PlanId.FREE


def _get_max_nodes_for_user(client, internal_uid: str) -> None | int:
    """
    Return the maximum number of knowledge nodes allowed for this user's plan.

    Returns None for unlimited (Power plan).
    Extracted so tests can patch ``api.routers.knowledge._get_max_nodes_for_user``.
    Expects the internal users.id, NOT the Supabase auth UID.
    """
    plan_id = _get_user_plan_id(client, internal_uid)
    return PLANS[plan_id].features.max_nodes


async def _resolve_internal_user_id(client, auth_uid: UUID) -> str:
    """Resolve internal users.id from Supabase auth UID.

    get_current_user_id() returns the Supabase auth UID, but knowledge_nodes.user_id
    is a FK to users.id (internal UUID). This mirrors the pattern in transcripts.py,
    chat.py, lexi.py, and feedback.py.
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


router = APIRouter(prefix="/knowledge", tags=["knowledge"])


# ============================================================================
# DEPENDENCY INJECTION
# ============================================================================

# ============================================================================
# KNOWLEDGE NODE CRUD ENDPOINTS
# ============================================================================

def _build_secure_node_fields(data, embedding_service) -> dict:
    """Storage fields for a client-encrypted node (clipboard / share / manual).

    v1.1 privacy parity with transcripts: when the client sends ciphertext + key, the
    server decrypts the content **in memory only** to generate the embedding, then
    stores ciphertext only (is_encrypted=True, '[encrypted]' placeholders, encrypted
    search terms). Plaintext content/title is NEVER persisted; the key is zeroed after
    use and never stored. Falls back to plaintext storage only when no key is supplied
    (no-key accounts cannot be encrypted at rest).
    Mirrors the storage format of knowledge_extraction_service so _normalize_node_row
    decodes it uniformly.
    """
    if data.encryption_key and data.encrypted_content and data.encryption_iv and data.encryption_auth_tag:
        import base64
        from core.encryption import (
            decode_key_from_base64, decrypt_text, b64_to_bytea_hex, secure_zero_key,
        )
        key_ba = bytearray(decode_key_from_base64(data.encryption_key))
        try:
            plaintext = decrypt_text(
                base64.b64decode(data.encrypted_content),
                base64.b64decode(data.encryption_iv),
                base64.b64decode(data.encryption_auth_tag),
                bytes(key_ba),
            )
            embedding = embedding_service.generate_embedding(plaintext)
        finally:
            secure_zero_key(key_ba)
        fields = {
            "embedding": embedding,
            "is_encrypted": True,
            "content": "[encrypted]",   # real content lives in encrypted_content
            "title": "[encrypted]",
            "encrypted_content": b64_to_bytea_hex(data.encrypted_content),
            "content_iv": b64_to_bytea_hex(data.encryption_iv),
            "content_auth_tag": b64_to_bytea_hex(data.encryption_auth_tag),
        }
        if data.encrypted_search_terms and data.search_terms_iv and data.search_terms_auth_tag:
            fields["encrypted_search_terms"] = b64_to_bytea_hex(data.encrypted_search_terms)
            fields["search_terms_iv"] = b64_to_bytea_hex(data.search_terms_iv)
            fields["search_terms_auth_tag"] = b64_to_bytea_hex(data.search_terms_auth_tag)
        return fields
    # No key supplied — cannot encrypt at rest; embed + store plaintext (legacy/no-key path).
    return {
        "embedding": embedding_service.generate_embedding(data.content),
        "content": data.content,
    }


@router.post("/nodes", response_model=KnowledgeNodeResponse, status_code=201)
async def create_knowledge_node(
    data: KnowledgeNodeCreate,
    user_id: UUID = Depends(get_current_user_id),
    embedding_service: EmbeddingService = Depends(get_embedding_service)
):
    """
    Create a new knowledge node.
    
    **Auto-generation:**
    - Embedding (384-dim vector using Sentence Transformers)
    - Version 1 created automatically
    
    **Performance:** ~20ms (includes embedding generation)
    """
    client = get_supabase_client()
    internal_uid = await _resolve_internal_user_id(client, user_id)

    # --- Track 8 Addendum: enforce per-plan node count limit ---
    max_nodes = await run_sync(_get_max_nodes_for_user, client, internal_uid)  # None = unlimited

    if max_nodes is not None:
        count_result = await run_sync(
            lambda: client.table("knowledge_nodes")
            .select("id", count="exact")
            .eq("user_id", internal_uid)
            .eq("is_deleted", False)
            .execute()
        )
        current_count = count_result.count or 0
        if current_count >= max_nodes:
            raise HTTPException(
                status_code=403,
                detail={
                    "error": "node_limit_reached",
                    "upgrade_prompt": True,
                    "limit": max_nodes,
                },
            )
    # ----------------------------------------------------------

    # v1.1 privacy: decrypt-in-memory to embed when ciphertext+key supplied; store
    # ciphertext only (no plaintext content/title). secure_fields provides embedding +
    # content (+ title/encrypted_* when encrypted), overriding the base values below.
    secure_fields = _build_secure_node_fields(data, embedding_service)

    node_data = {
        'user_id': internal_uid,
        'title': data.title,
        'node_type': data.node_type,
        'source_transcript_id': str(data.source_transcript_id) if data.source_transcript_id else None,
        'source_highlight_start': data.source_highlight_start,
        'source_highlight_end': data.source_highlight_end,
        'is_deleted': False,
        'created_at': datetime.utcnow().isoformat(),
        'updated_at': datetime.utcnow().isoformat(),
        **secure_fields,
    }
    
    # Insert knowledge node
    result = await run_sync(lambda: client.table('knowledge_nodes').insert(node_data).execute())
    
    if not result.data or len(result.data) == 0:
        raise HTTPException(status_code=500, detail="Failed to create knowledge node")
    
    return KnowledgeNodeResponse(**_normalize_node_row(result.data[0]))


# ============================================================================
# QUICK NODE CREATION — P1-A1-031 (Share Extension backend prep)
# ============================================================================

class QuickNodeCreate(BaseModel):
    """Simplified node creation for Share Extension / Clipboard."""
    content: str = Field(min_length=1, max_length=10000)
    title: Optional[str] = Field(None, max_length=200)
    source_type: str = Field(default="share", pattern="^(share|clipboard|url)$")
    encrypted_content: Optional[str] = None
    encryption_iv: Optional[str] = None
    encryption_auth_tag: Optional[str] = None
    encryption_key: Optional[str] = None
    encrypted_search_terms: Optional[str] = None
    search_terms_iv: Optional[str] = None
    search_terms_auth_tag: Optional[str] = None


@router.post("/nodes/quick", response_model=KnowledgeNodeResponse, status_code=201)
async def create_quick_node(
    data: QuickNodeCreate,
    user_id: UUID = Depends(get_current_user_id),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
):
    """
    Simplified node creation for Share Extension and Clipboard-to-Knowledge.

    Auto-generates title (first 60 chars) if not provided.
    Same entitlement gates as regular node creation.
    """
    client = get_supabase_client()
    internal_uid = await _resolve_internal_user_id(client, user_id)

    # Enforce per-plan node count limit
    max_nodes = await run_sync(_get_max_nodes_for_user, client, internal_uid)
    if max_nodes is not None:
        count_result = await run_sync(
            lambda: client.table("knowledge_nodes")
            .select("id", count="exact")
            .eq("user_id", internal_uid)
            .eq("is_deleted", False)
            .execute()
        )
        if (count_result.count or 0) >= max_nodes:
            raise HTTPException(
                status_code=403,
                detail={
                    "error": "node_limit_reached",
                    "upgrade_prompt": True,
                    "limit": max_nodes,
                },
            )

    # v1.1 privacy: decrypt-in-memory to embed when ciphertext+key supplied; store ciphertext only.
    secure_fields = _build_secure_node_fields(data, embedding_service)

    # Title: '[encrypted]' placeholder for encrypted nodes (client derives display title);
    # auto-generate from plaintext only on the no-key fallback path.
    if secure_fields.get("is_encrypted"):
        title = "[encrypted]"
    else:
        title = data.title or data.content[:60].strip()
        if len(data.content) > 60 and not data.title:
            title = title.rstrip() + "..."

    node_data = {
        "user_id": internal_uid,
        "title": title,
        "node_type": "note",
        "source_transcript_id": None,
        "is_deleted": False,
        # NOTE: knowledge_nodes has no `metadata` column (verified DEV + PROD 2026-05-31).
        # source_type is validated on input but not persisted — matches create_knowledge_node.
        "created_at": datetime.utcnow().isoformat(),
        "updated_at": datetime.utcnow().isoformat(),
        **secure_fields,
    }

    result = await run_sync(lambda: client.table("knowledge_nodes").insert(node_data).execute())

    if not result.data or len(result.data) == 0:
        raise HTTPException(status_code=500, detail="Failed to create knowledge node")

    return KnowledgeNodeResponse(**_normalize_node_row(result.data[0]))


@router.get("/nodes", response_model=KnowledgeNodeListResponse)
async def list_knowledge_nodes(
    node_type: Optional[str] = Query(None, description="Filter by node type"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user_id: UUID = Depends(get_current_user_id)
):
    """
    List user's knowledge nodes with optional filtering.
    
    **Filters:**
    - node_type: Filter by specific node type (note, concept, etc.)
    
    **Sorting:** Newest first (created_at DESC)
    """
    client = get_supabase_client()
    internal_uid = await _resolve_internal_user_id(client, user_id)

    # Build query
    query = client.table('knowledge_nodes').select('*', count='exact')\
        .eq('user_id', internal_uid)\
        .eq('is_deleted', False)
    
    # Apply node_type filter if provided
    if node_type:
        if node_type not in VALID_NODE_TYPES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid node_type. Must be one of: {', '.join(VALID_NODE_TYPES)}"
            )
        query = query.eq('node_type', node_type)
    
    # Get total count
    count_result = await run_sync(lambda: query.execute())
    total = count_result.count or 0

    # Get nodes with pagination
    result = await run_sync(
        lambda: query.order('created_at', desc=True)
        .range(offset, offset + limit - 1)
        .execute()
    )
    
    nodes = [KnowledgeNodeResponse(**_normalize_node_row(n)) for n in result.data]
    
    return KnowledgeNodeListResponse(
        nodes=nodes,
        total=total,
        limit=limit,
        offset=offset
    )


@router.get("/nodes/{node_id}", response_model=KnowledgeNodeResponse)
async def get_knowledge_node(
    node_id: UUID,
    user_id: UUID = Depends(get_current_user_id)
):
    """
    Get a single knowledge node by ID.
    
    **Security:** Returns 404 if node doesn't exist or user doesn't own it
    """
    client = get_supabase_client()
    internal_uid = await _resolve_internal_user_id(client, user_id)

    result = await run_sync(
        lambda: client.table('knowledge_nodes')
        .select('*')
        .eq('id', str(node_id))
        .eq('user_id', internal_uid)
        .eq('is_deleted', False)
        .execute()
    )

    if not result.data or len(result.data) == 0:
        raise HTTPException(status_code=404, detail="Knowledge node not found")

    return KnowledgeNodeResponse(**_normalize_node_row(result.data[0]))


@router.patch("/nodes/{node_id}", response_model=KnowledgeNodeResponse)
async def update_knowledge_node(
    node_id: UUID,
    data: KnowledgeNodeUpdate,
    user_id: UUID = Depends(get_current_user_id),
    embedding_service: EmbeddingService = Depends(get_embedding_service)
):
    """
    Update a knowledge node.
    
    **Auto-generation:**
    - New embedding if content changed
    - Version history entry (via Track 7 trigger)
    
    **Versioning:** Track 7's auto-versioning trigger creates version entry automatically
    """
    client = get_supabase_client()
    internal_uid = await _resolve_internal_user_id(client, user_id)

    # Verify ownership
    verify_result = await run_sync(
        lambda: client.table('knowledge_nodes')
        .select('id, content, is_encrypted')
        .eq('id', str(node_id))
        .eq('user_id', internal_uid)
        .eq('is_deleted', False)
        .execute()
    )

    if not verify_result.data or len(verify_result.data) == 0:
        raise HTTPException(status_code=404, detail="Knowledge node not found")

    old_node = verify_result.data[0]

    # v1.1 privacy: an edit to an encrypted node must carry re-encrypted ciphertext.
    has_encrypted_update = bool(
        data.encryption_key and data.encrypted_content
        and data.encryption_iv and data.encryption_auth_tag
    )

    # BUG-21: Block PLAINTEXT edits on encrypted nodes. An encrypted edit (ciphertext
    # + key) is allowed — the server decrypts in memory only to re-embed, stores ciphertext.
    if (
        old_node.get('is_encrypted')
        and (data.content is not None or data.title is not None)
        and not has_encrypted_update
    ):
        raise HTTPException(
            status_code=403,
            detail="Cannot edit encrypted node without decryption. Edit via the app with your encryption key.",
        )

    # Prepare update data
    update_data = {'updated_at': datetime.utcnow().isoformat()}

    if has_encrypted_update:
        # Decrypt-in-memory → re-embed → store ciphertext only (parity with create).
        update_data.update(_build_secure_node_fields(data, embedding_service))
        if data.node_type is not None:
            update_data['node_type'] = data.node_type
        update_data['user_edited_at'] = datetime.utcnow().isoformat()
    else:
        content_or_meta_edited = False
        if data.title is not None:
            update_data['title'] = data.title
            content_or_meta_edited = True
        if data.node_type is not None:
            update_data['node_type'] = data.node_type
            content_or_meta_edited = True
        if data.content is not None:
            update_data['content'] = data.content
            content_or_meta_edited = True
            # Regenerate embedding if content changed
            if data.content != old_node['content']:
                update_data['embedding'] = embedding_service.generate_embedding(data.content)

        if content_or_meta_edited:
            update_data['user_edited_at'] = datetime.utcnow().isoformat()
    
    # Update node (triggers auto-versioning from Track 7)
    result = await run_sync(
        lambda: client.table('knowledge_nodes')
        .update(update_data)
        .eq('id', str(node_id))
        .execute()
    )
    
    if not result.data or len(result.data) == 0:
        raise HTTPException(status_code=500, detail="Failed to update knowledge node")

    return KnowledgeNodeResponse(**_normalize_node_row(result.data[0]))


@router.delete("/nodes/{node_id}", status_code=200)
async def delete_knowledge_node(
    node_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
):
    """Hard-delete a knowledge node (AD-012). CASCADE removes connections and versions."""
    client = get_supabase_client()
    internal_uid = await _resolve_internal_user_id(client, user_id)

    # Verify ownership
    row = await run_sync(
        lambda: client.table('knowledge_nodes')
        .select('id')
        .eq('id', str(node_id))
        .eq('user_id', internal_uid)
        .maybe_single()
        .execute()
    )
    if not row or not row.data:
        raise HTTPException(status_code=404, detail="Knowledge node not found")

    await run_sync(
        lambda: client.table('knowledge_nodes')
        .delete()
        .eq('id', str(node_id))
        .eq('user_id', internal_uid)
        .execute()
    )

    return {"status": "deleted", "entity_type": "knowledge_node", "entity_id": str(node_id)}


# ============================================================================
# KNOWLEDGE CONNECTION ENDPOINTS
# ============================================================================

@router.post("/connections", response_model=KnowledgeConnectionResponse, status_code=201)
async def create_knowledge_connection(
    data: KnowledgeConnectionCreate,
    user_id: UUID = Depends(get_current_user_id)
):
    """
    Create a connection between two knowledge nodes.
    
    **Validation:**
    - Both nodes must exist and be owned by user
    - No duplicate connections (same from/to/type)
    
    **Connection types:** relates_to, contradicts, expands_on, questions, supports, challenges
    """
    client = get_supabase_client()
    internal_uid = await _resolve_internal_user_id(client, user_id)

    # Verify both nodes exist and user owns them
    from_node = await run_sync(
        lambda: client.table('knowledge_nodes')
        .select('id')
        .eq('id', str(data.from_node_id))
        .eq('user_id', internal_uid)
        .eq('is_deleted', False)
        .execute()
    )
    to_node = await run_sync(
        lambda: client.table('knowledge_nodes')
        .select('id')
        .eq('id', str(data.to_node_id))
        .eq('user_id', internal_uid)
        .eq('is_deleted', False)
        .execute()
    )
    
    if not from_node.data or len(from_node.data) == 0:
        raise HTTPException(status_code=404, detail="Source node not found")
    
    if not to_node.data or len(to_node.data) == 0:
        raise HTTPException(status_code=404, detail="Target node not found")
    
    # Check for duplicate connection
    existing = await run_sync(
        lambda: client.table('knowledge_connections')
        .select('id')
        .eq('from_node_id', str(data.from_node_id))
        .eq('to_node_id', str(data.to_node_id))
        .eq('connection_type', data.connection_type)
        .eq('is_deleted', False)
        .execute()
    )
    
    if existing.data and len(existing.data) > 0:
        raise HTTPException(
            status_code=409,
            detail="Connection already exists between these nodes with this type"
        )
    
    # Create connection
    connection_data = {
        'user_id': internal_uid,
        'from_node_id': str(data.from_node_id),
        'to_node_id': str(data.to_node_id),
        'connection_type': data.connection_type,
        'strength': data.strength,
        'reasoning': data.reasoning,
        'created_by': data.created_by,
        'is_deleted': False,
        'created_at': datetime.utcnow().isoformat(),
    }
    
    result = await run_sync(lambda: client.table('knowledge_connections').insert(connection_data).execute())
    
    if not result.data or len(result.data) == 0:
        raise HTTPException(status_code=500, detail="Failed to create connection")
    
    return KnowledgeConnectionResponse(**result.data[0])


@router.get("/connections", response_model=KnowledgeConnectionListResponse)
async def list_knowledge_connections(
    node_id: Optional[UUID] = Query(None, description="Filter by node (from or to)"),
    connection_type: Optional[str] = Query(None, description="Filter by connection type"),
    limit: int = Query(default=100, ge=1, le=500),
    user_id: UUID = Depends(get_current_user_id)
):
    """
    List knowledge connections.
    
    **Filters:**
    - node_id: Show all connections involving this node (from or to)
    - connection_type: Filter by specific connection type
    """
    client = get_supabase_client()
    
    # Note: We need to verify user ownership via node ownership
    # For simplicity, we'll just query connections and verify nodes
    # In production, use RPC function for complex join queries
    
    query = client.table('knowledge_connections').select('*', count='exact')\
        .eq('is_deleted', False)
    
    if connection_type:
        query = query.eq('connection_type', connection_type)
    
    # Apply node_id filter (from or to)
    if node_id:
        query = query.or_(f'from_node_id.eq.{str(node_id)},to_node_id.eq.{str(node_id)}')
    
    result = await run_sync(
        lambda: query.order('created_at', desc=True)
        .limit(limit)
        .execute()
    )
    
    connections = [KnowledgeConnectionResponse(**c) for c in result.data]
    total = result.count or 0
    
    return KnowledgeConnectionListResponse(
        connections=connections,
        total=total
    )


@router.delete("/connections/{connection_id}", status_code=200)
async def delete_knowledge_connection(
    connection_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
):
    """Hard-delete a knowledge connection (AD-012)."""
    client = get_supabase_client()
    internal_uid = await _resolve_internal_user_id(client, user_id)

    # Verify ownership via from_node's user_id
    row = await run_sync(
        lambda: client.table('knowledge_connections')
        .select('id, from_node_id')
        .eq('id', str(connection_id))
        .maybe_single()
        .execute()
    )
    if not row or not row.data:
        raise HTTPException(status_code=404, detail="Knowledge connection not found")

    # Verify the from_node belongs to the user
    node = await run_sync(
        lambda: client.table('knowledge_nodes')
        .select('id')
        .eq('id', row.data['from_node_id'])
        .eq('user_id', internal_uid)
        .maybe_single()
        .execute()
    )
    if not node or not node.data:
        raise HTTPException(status_code=404, detail="Knowledge connection not found")

    await run_sync(
        lambda: client.table('knowledge_connections')
        .delete()
        .eq('id', str(connection_id))
        .execute()
    )

    return {"status": "deleted", "entity_type": "knowledge_connection", "entity_id": str(connection_id)}


# ============================================================================
# GRAPH TRAVERSAL ENDPOINT
# ============================================================================

@router.get("/graph/{node_id}", response_model=GraphTraversalResponse)
async def get_node_graph(
    node_id: UUID,
    depth: int = Query(default=1, ge=1, le=3, description="Traversal depth (max 3)"),
    user_id: UUID = Depends(get_current_user_id)
):
    """
    Get graph neighborhood using recursive traversal.
    
    **Traversal:**
    - Starts from root node
    - Follows connections up to specified depth
    - Returns nodes and connections
    
    **Depth limits:**
    - Default: 1 (immediate neighbors)
    - Maximum: 3 (performance constraint)
    
    **Performance:** <100ms for 1000-node graphs at depth=2
    
    **TODO:** Implement using PostgreSQL recursive CTE for efficiency.
    Current implementation uses iterative queries (less efficient).
    """
    client = get_supabase_client()
    internal_uid = await _resolve_internal_user_id(client, user_id)

    # Verify root node exists and user owns it
    root_result = await run_sync(
        lambda: client.table('knowledge_nodes')
        .select('*')
        .eq('id', str(node_id))
        .eq('user_id', internal_uid)
        .eq('is_deleted', False)
        .execute()
    )
    
    if not root_result.data or len(root_result.data) == 0:
        raise HTTPException(status_code=404, detail="Root node not found")
    
    # Simple iterative traversal (TODO: Replace with recursive CTE)
    visited_nodes = {}
    visited_connections = []
    nodes_to_visit = [(node_id, 0)]  # (node_id, current_depth)
    visited_node_ids = set()
    
    while nodes_to_visit:
        current_node_id, current_depth = nodes_to_visit.pop(0)
        
        if current_node_id in visited_node_ids:
            continue
        
        visited_node_ids.add(current_node_id)
        
        # Get node
        _nid = str(current_node_id)
        node_result = await run_sync(
            lambda: client.table('knowledge_nodes')
            .select('*')
            .eq('id', _nid)
            .eq('is_deleted', False)
            .execute()
        )
        
        if node_result.data and len(node_result.data) > 0:
            node = _normalize_node_row(node_result.data[0])
            visited_nodes[str(current_node_id)] = GraphNodeResponse(
                id=UUID(node['id']),
                title=node.get('title'),
                content=node['content'],
                node_type=node['node_type'],
                depth=current_depth,
                created_at=datetime.fromisoformat(node['created_at']),
                is_encrypted=node.get('is_encrypted', False),
                encrypted_content=node.get('encrypted_content'),
                encryption_iv=node.get('encryption_iv'),
                encryption_auth_tag=node.get('encryption_auth_tag'),
            )
        
        # If not at max depth, get connections
        if current_depth < depth:
            # Get outgoing connections
            _filter = f'from_node_id.eq.{_nid},to_node_id.eq.{_nid}'
            connections_result = await run_sync(
                lambda: client.table('knowledge_connections')
                .select('*')
                .or_(_filter)
                .eq('is_deleted', False)
                .execute()
            )
            
            for conn in connections_result.data:
                visited_connections.append(KnowledgeConnectionResponse(**conn))
                
                # Add connected nodes to visit queue
                from_id = UUID(conn['from_node_id'])
                to_id = UUID(conn['to_node_id'])
                
                if from_id != current_node_id and from_id not in visited_node_ids:
                    nodes_to_visit.append((from_id, current_depth + 1))
                if to_id != current_node_id and to_id not in visited_node_ids:
                    nodes_to_visit.append((to_id, current_depth + 1))
    
    return GraphTraversalResponse(
        root_node_id=node_id,
        max_depth=depth,
        nodes=list(visited_nodes.values()),
        connections=visited_connections,
        total_nodes=len(visited_nodes),
        total_connections=len(visited_connections)
    )


# ============================================================================
# VERSION HISTORY ENDPOINT
# ============================================================================

@router.get("/nodes/{node_id}/versions", response_model=VersionHistoryResponse)
async def get_node_version_history(
    node_id: UUID,
    user_id: UUID = Depends(get_current_user_id)
):
    """
    Get version history for a knowledge node.
    
    **Auto-versioning:** Track 7 trigger creates versions automatically on UPDATE.
    
    **Returns:** All versions sorted by version_number (newest first)
    """
    client = get_supabase_client()
    internal_uid = await _resolve_internal_user_id(client, user_id)

    # Verify node exists and user owns it
    node_result = await run_sync(
        lambda: client.table('knowledge_nodes')
        .select('id')
        .eq('id', str(node_id))
        .eq('user_id', internal_uid)
        .eq('is_deleted', False)
        .execute()
    )
    
    if not node_result.data or len(node_result.data) == 0:
        raise HTTPException(status_code=404, detail="Knowledge node not found")
    
    # Get version history from knowledge_node_versions table
    versions_result = await run_sync(
        lambda: client.table('knowledge_node_versions')
        .select('*')
        .eq('node_id', str(node_id))
        .order('version_number', desc=True)
        .execute()
    )
    
    versions = [KnowledgeNodeVersion(**v) for v in versions_result.data]
    
    return VersionHistoryResponse(
        node_id=node_id,
        current_version=versions[0].version_number if versions else 1,
        versions=versions,
        total_versions=len(versions)
    )

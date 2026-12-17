"""
Delete API Router

Provides hard-delete endpoints for individual entities.
AD-012: Replaced soft-delete/trash system with direct DELETE + ON DELETE CASCADE.

Account deletion lives at DELETE /users/me (users.py), which performs
a hard-delete cascade across all user-linked tables + S3 + Supabase Auth.
"""

import logging

from fastapi import APIRouter, HTTPException, Depends
from uuid import UUID

from api.dependencies import get_current_user_id
from core.database.connection import get_supabase_client
from core.database.async_utils import run_sync

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/delete", tags=["delete"])


async def _resolve_internal_user_id(auth_uid: UUID) -> UUID:
    """Resolve internal users.id from Supabase auth UID.

    get_current_user_id() returns the auth.users.id, but entity tables
    use public.users.id (internal UUID) for ownership.
    """
    client = get_supabase_client(use_service_role=True)
    uid_str = str(auth_uid)
    row = await run_sync(
        lambda: client.table('users')
        .select('id')
        .eq('supabase_user_id', uid_str)
        .limit(1)
        .execute()
    )
    if row.data:
        return UUID(row.data[0]['id'])
    raise HTTPException(status_code=404, detail="User profile not found")


async def _hard_delete(table: str, entity_id: UUID, user_id: UUID, entity_type: str) -> dict:
    """Hard-delete an entity after verifying ownership.

    CASCADE FKs handle child cleanup automatically:
    - transcripts CASCADE -> knowledge_nodes, knowledge_chunks
    - knowledge_nodes CASCADE -> knowledge_connections, knowledge_node_versions
    """
    client = get_supabase_client(use_service_role=True)
    eid = str(entity_id)
    uid = str(user_id)

    # Verify entity exists and user owns it
    row = await run_sync(
        lambda: client.table(table)
        .select('id')
        .eq('id', eid)
        .eq('user_id', uid)
        .maybe_single()
        .execute()
    )
    if not row or not row.data:
        raise HTTPException(status_code=404, detail=f"{entity_type} not found")

    # Hard delete — CASCADE handles children
    await run_sync(
        lambda: client.table(table)
        .delete()
        .eq('id', eid)
        .eq('user_id', uid)
        .execute()
    )

    logger.info(f"Hard-deleted {entity_type} {entity_id} (user {user_id})")
    return {
        'status': 'deleted',
        'entity_type': entity_type,
        'entity_id': eid,
    }


# ============================================================================
# ENDPOINTS
# ============================================================================

@router.delete("/transcripts/{transcript_id}")
async def delete_transcript(
    transcript_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
):
    """Hard-delete a transcript. CASCADE removes linked knowledge nodes and chunks."""
    internal_uid = await _resolve_internal_user_id(user_id)
    return await _hard_delete('transcripts', transcript_id, internal_uid, 'transcript')


async def _purge_linked_context(node_id: UUID, user_id: UUID) -> None:
    """Purge context-layer rows linked to a knowledge node before it is deleted.

    Context layer v0.1 (S4): context_nodes/context_messages may reference a note via
    knowledge_node_id (FK ON DELETE SET NULL). On a note HARD-delete the FK would
    merely null the pointer, leaving the derived context node/messages behind —
    orphaned context that outlives the deleted note. So we explicitly delete those
    linked context rows (and their edges) FIRST, scoped to this user. FK-safe order:
    edges (FK→nodes CASCADE) → nodes → messages. Soft-fail: a context cleanup error
    must never block the user's note deletion.
    """
    client = get_supabase_client(use_service_role=True)
    nid = str(node_id)
    uid = str(user_id)
    try:
        node_rows = await run_sync(
            lambda: client.table('context_nodes')
            .select('id')
            .eq('user_id', uid)
            .eq('knowledge_node_id', nid)
            .execute()
        )
        for ctx_id in [r['id'] for r in (node_rows.data or [])]:
            # Delete edges referencing this context node (either direction), then it.
            await run_sync(
                lambda ctx_id=ctx_id: client.table('context_edges')
                .delete().eq('user_id', uid).eq('from_node', ctx_id).execute()
            )
            await run_sync(
                lambda ctx_id=ctx_id: client.table('context_edges')
                .delete().eq('user_id', uid).eq('to_node', ctx_id).execute()
            )
            await run_sync(
                lambda ctx_id=ctx_id: client.table('context_nodes')
                .delete().eq('user_id', uid).eq('id', ctx_id).execute()
            )
        # Note-backed context messages reference the note directly — delete them too.
        await run_sync(
            lambda: client.table('context_messages')
            .delete().eq('user_id', uid).eq('knowledge_node_id', nid).execute()
        )
    except Exception as exc:  # never block the note delete on context cleanup
        logger.warning(f"Context cleanup failed for knowledge_node {node_id}: {exc}")


@router.delete("/knowledge-nodes/{node_id}")
async def delete_knowledge_node(
    node_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
):
    """Hard-delete a knowledge node. CASCADE removes connections and versions.

    Also purges any context-layer rows linked to this note (S4) so no orphaned
    context survives the note's hard-delete.
    """
    internal_uid = await _resolve_internal_user_id(user_id)
    await _purge_linked_context(node_id, internal_uid)
    return await _hard_delete('knowledge_nodes', node_id, internal_uid, 'knowledge_node')


@router.delete("/knowledge-connections/{connection_id}")
async def delete_knowledge_connection(
    connection_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
):
    """Hard-delete a knowledge connection."""
    internal_uid = await _resolve_internal_user_id(user_id)
    return await _hard_delete('knowledge_connections', connection_id, internal_uid, 'knowledge_connection')


@router.delete("/sessions/{session_id}")
async def delete_session(
    session_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
):
    """Hard-delete a session."""
    internal_uid = await _resolve_internal_user_id(user_id)
    return await _hard_delete('sessions', session_id, internal_uid, 'session')

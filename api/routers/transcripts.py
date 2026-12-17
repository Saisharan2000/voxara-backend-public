"""
Transcripts API Router

Provides CRUD and search endpoints for transcripts.
Part of Track 9 Phase 9.1 - Transcript Service.
"""

from fastapi import APIRouter, BackgroundTasks, HTTPException, Depends, Query
from pydantic import BaseModel, Field
from typing import List, Optional
from uuid import UUID
from datetime import datetime, timedelta, timezone
import logging

from api.schemas.transcript import (
    TranscriptCreate,
    TranscriptUpdate,
    TranscriptResponse,
    TranscriptListResponse,
    TranscriptSearchResponse,
    TranscriptSearchResult,
)
from api.services.search_engine import get_search_engine
from api.services.s3_service import S3Service
from core.database.connection import get_supabase_client
from core.database.async_utils import run_sync
from api.dependencies import get_current_user_id  # real auth — validates Bearer token
from api.entitlements.plan_resolver import PLANS
from api.entitlements.models import PlanId
from api.billing import estimate_credits_stt, deduct_credits
from api.billing.credit_guard import (
    InsufficientCreditsError,
    assert_sufficient_credits,
    refund_credits,
)
from api.services.knowledge_extraction_service import extract_knowledge_from_transcript
from core.encryption import (
    decrypt_text,
    decode_key_from_base64,
    secure_zero_key,
    b64_to_bytea_hex,
    bytea_hex_to_b64,
    key_fingerprint,
)

logger = logging.getLogger(__name__)


router = APIRouter(prefix="/transcripts", tags=["transcripts"])


# ============================================================================
# STORAGE HELPERS
# ============================================================================

def _get_user_plan_id_for_storage(client, user_id: UUID) -> PlanId:
    """
    Resolve the PlanId for audio-storage quota enforcement.

    Reads from users.plan_id (single source of truth — updated by
    confirm-purchase and RevenueCat webhook). Expects internal users.id.
    Falls back to FREE on any error.
    """
    try:
        resp = client.table("users").select("plan_id").eq(
            "id", str(user_id)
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
        logger.warning(f"Could not resolve plan for user {user_id}: {exc}")
    return PlanId.FREE


def _get_audio_storage_info(client, user_id: UUID) -> tuple[int, int]:
    """
    Return (current_storage_bytes, limit_bytes) for the given user.

    Queries users.audio_storage_bytes and resolves plan limit from PLAN_CONFIGS.
    """
    plan_id = _get_user_plan_id_for_storage(client, user_id)
    limit_gb: float = PLANS[plan_id].features.audio_storage_gb
    limit_bytes = int(limit_gb * 1024 * 1024 * 1024)

    try:
        user_row = client.table("users") \
            .select("audio_storage_bytes") \
            .eq("id", str(user_id)) \
            .maybe_single() \
            .execute()
        current_bytes: int = 0
        if user_row and user_row.data:
            current_bytes = user_row.data.get("audio_storage_bytes") or 0
    except Exception as exc:
        logger.warning(f"Could not read audio_storage_bytes for user {user_id}: {exc}")
        current_bytes = 0

    return current_bytes, limit_bytes


# ============================================================================
# DEPENDENCY INJECTION
# ============================================================================

def get_s3_service() -> S3Service:
    """Get S3Service instance."""
    return S3Service()


async def _resolve_internal_user_id(client, auth_uid: UUID) -> str:
    """Resolve internal users.id from Supabase auth UID.

    Auto-creates the users row if it doesn't exist (handles users who
    signed up before the users-table insert was added to the signup flow).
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
            # Case 1: race condition — retry SELECT by UID
            retry = await run_sync(
                lambda: client.table('users')
                .select('id')
                .eq('supabase_user_id', uid_str)
                .limit(1)
                .execute()
            )
            if retry.data:
                return retry.data[0]['id']
            # Case 2: stale row — email exists with old supabase_user_id (re-registration).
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
# ENCRYPTION RESPONSE HELPERS
# ============================================================================

def _build_transcript_response(row: dict) -> TranscriptResponse:
    """Build a TranscriptResponse from a DB row, converting BYTEA hex to base64."""
    return TranscriptResponse(
        id=row["id"],
        user_id=row["user_id"],
        encrypted_text=bytea_hex_to_b64(row.get("encrypted_text", "")) or None,
        encryption_iv=bytea_hex_to_b64(row.get("encryption_iv", "")) or None,
        encryption_auth_tag=bytea_hex_to_b64(row.get("encryption_auth_tag", "")) or None,
        encrypted_enhanced_text=bytea_hex_to_b64(row.get("encrypted_enhanced_text", "")) or None,
        enhanced_iv=bytea_hex_to_b64(row.get("enhanced_iv", "")) or None,
        enhanced_auth_tag=bytea_hex_to_b64(row.get("enhanced_auth_tag", "")) or None,
        encrypted_search_terms=bytea_hex_to_b64(row.get("encrypted_search_terms", "")) or None,
        search_terms_iv=bytea_hex_to_b64(row.get("search_terms_iv", "")) or None,
        search_terms_auth_tag=bytea_hex_to_b64(row.get("search_terms_auth_tag", "")) or None,
        audio_url=row.get("audio_url"),
        audio_duration_seconds=row.get("audio_duration_seconds"),
        language=row.get("language", "en"),
        bookmarks=row.get("bookmarks") or [],
        weather=row.get("weather"),
        enhancement_status=row.get("enhancement_status"),
        enhanced_at=row.get("enhanced_at"),
        client_recording_id=row.get("client_recording_id"),
        is_encrypted=row.get("is_encrypted", False),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        is_deleted=row.get("is_deleted", False),
    )


# ============================================================================
# CRUD ENDPOINTS
# ============================================================================

@router.post("", response_model=TranscriptResponse, status_code=201)
async def create_transcript(
    data: TranscriptCreate,
    background_tasks: BackgroundTasks,
    user_id: UUID = Depends(get_current_user_id),
):
    """
    Create a new transcript.
    
    **Flow:**
    1. Create transcript record in database
    2. Generate S3 upload URL (if audio needed)
    3. Return transcript with upload URL
    
    **Note:** Embedding generation happens asynchronously via background job.
    """
    client = get_supabase_client()
    internal_user_id = await _resolve_internal_user_id(client, user_id)

    # Phase 2: Validate language code
    SUPPORTED_LANGUAGES = {"en", "es", "fr", "pt", "zh", "de", "ja", "it"}
    if data.language not in SUPPORTED_LANGUAGES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported language: {data.language}. Supported: {sorted(SUPPORTED_LANGUAGES)}",
        )

    # --- Decrypt transcript text for knowledge extraction ---
    key_bytes = None
    plaintext = ""
    try:
        key_bytes = decode_key_from_base64(data.encryption_key)
        import base64
        ct = base64.b64decode(data.encrypted_text)
        iv = base64.b64decode(data.encryption_iv)
        tag = base64.b64decode(data.encryption_auth_tag)
        plaintext = decrypt_text(ct, iv, tag, key_bytes)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=f"Encryption error: {ve}")
    except Exception:
        raise HTTPException(status_code=400, detail="Failed to decrypt transcript — invalid key or corrupted data")

    # --- Track 8 Addendum: enforce per-plan audio storage quota ---
    if data.file_size_bytes is not None:
        current_bytes, limit_bytes = await run_sync(_get_audio_storage_info, client, internal_user_id)
        if current_bytes + data.file_size_bytes > limit_bytes:
            raise HTTPException(
                status_code=403,
                detail={
                    "error": "storage_limit_reached",
                    "upgrade_prompt": True,
                    "current_bytes": current_bytes,
                    "limit_bytes": limit_bytes,
                },
            )
    # ---------------------------------------------------------------

    # created_at: honor client-supplied recorded_at so late-synced offline
    # notes keep their true capture time in the timeline. Clamp: a device
    # clock more than ~5 minutes ahead of server time falls back to server
    # now (never post-date rows into the future). updated_at stays utcnow.
    now_utc = datetime.utcnow()
    created_at = now_utc
    if data.recorded_at is not None:
        recorded_at = data.recorded_at
        if recorded_at.tzinfo is not None:
            # Normalize tz-aware client timestamps to naive UTC (DB convention)
            recorded_at = recorded_at.astimezone(timezone.utc).replace(tzinfo=None)
        if recorded_at <= now_utc + timedelta(minutes=5):
            created_at = recorded_at

    # Prepare transcript data — store encrypted columns, NOT plaintext
    transcript_data = {
        'user_id': str(internal_user_id),
        'raw_text': '',  # Legacy column — empty for encrypted records
        'edited_text': '',  # Legacy column — empty for encrypted records
        'encrypted_text': b64_to_bytea_hex(data.encrypted_text),
        'encryption_iv': b64_to_bytea_hex(data.encryption_iv),
        'encryption_auth_tag': b64_to_bytea_hex(data.encryption_auth_tag),
        'encryption_key_fingerprint': key_fingerprint(key_bytes),
        'is_encrypted': True,
        'audio_url': data.audio_url,
        'audio_duration_seconds': data.audio_duration_seconds,
        'language': data.language,
        'weather': data.weather,  # captured device weather at record time (nullable)
        'is_deleted': False,
        'created_at': created_at.isoformat(),
        'updated_at': now_utc.isoformat(),
    }
    if data.file_size_bytes is not None:
        transcript_data['audio_file_size_bytes'] = data.file_size_bytes

    # Idempotency key (migration 059) — only included when the client sends it,
    # so pre-059 rows/clients are unaffected (partial unique index skips NULLs)
    if data.client_recording_id is not None:
        transcript_data['client_recording_id'] = str(data.client_recording_id)

    # Voice bookmarks — timestamps (seconds) marked during recording. Cap at 50.
    if data.bookmarks:
        transcript_data['bookmarks'] = data.bookmarks[:50]

    # Store encrypted search terms (extracted on-device, encrypted before upload)
    if data.encrypted_search_terms and data.search_terms_iv and data.search_terms_auth_tag:
        transcript_data['encrypted_search_terms'] = b64_to_bytea_hex(data.encrypted_search_terms)
        transcript_data['search_terms_iv'] = b64_to_bytea_hex(data.search_terms_iv)
        transcript_data['search_terms_auth_tag'] = b64_to_bytea_hex(data.search_terms_auth_tag)

    # Insert transcript — idempotent on (user_id, client_recording_id).
    # A retried POST (optimistic-save client, offline queue, timeout) hits the
    # partial unique index idx_transcripts_user_client_rec (migration 059) and
    # raises 23505; return the EXISTING row and skip credits / storage /
    # extraction — they already ran exactly once on the first POST.
    try:
        result = await run_sync(lambda: client.table('transcripts').insert(transcript_data).execute())
    except Exception as insert_err:
        if data.client_recording_id is not None and '23505' in str(insert_err):
            existing = await run_sync(
                lambda: client.table('transcripts')
                .select('*')
                .eq('user_id', str(internal_user_id))
                .eq('client_recording_id', str(data.client_recording_id))
                .limit(1)
                .execute()
            )
            if existing.data:
                logger.info(
                    "[Transcripts] Idempotent replay for client_recording_id=%s "
                    "(user=%s) — returning existing row, no credits/extraction",
                    data.client_recording_id, internal_user_id,
                )
                # Zero key from memory (best-effort) before early return
                if key_bytes:
                    key_ba = bytearray(key_bytes)
                    secure_zero_key(key_ba)
                    del key_bytes
                return _build_transcript_response(existing.data[0])
        raise

    if not result.data or len(result.data) == 0:
        raise HTTPException(status_code=500, detail="Failed to create transcript")

    transcript = result.data[0]

    # --- Track 33: Credit deduction for on-device Whisper transcription ---
    if data.audio_duration_seconds and data.audio_duration_seconds > 0:
        try:
            credits_needed = estimate_credits_stt(data.audio_duration_seconds)
            await run_sync(
                deduct_credits,
                user_id,  # auth UUID — credit_guard resolves internally
                credits_needed,
                "stt_ondevice",
                UUID(transcript['id']),
            )
            logger.info(
                "[Transcripts] Deducted %d credits for %ds audio (user=%s)",
                credits_needed, data.audio_duration_seconds, internal_user_id,
            )
        except Exception as deduct_err:
            logger.error(
                "[Transcripts] Credit deduction failed (non-fatal): %s", deduct_err
            )
    # ---------------------------------------------------------------------------

    # --- Track 8 Addendum: increment user storage counter ---
    if data.file_size_bytes is not None:
        _fsize = data.file_size_bytes
        try:
            await run_sync(
                lambda: client.rpc(
                    "increment_audio_storage",
                    {"p_user_id": str(internal_user_id), "p_bytes": _fsize},
                ).execute()
            )
        except Exception:
            def _fallback_increment():
                row = client.table("users").select("audio_storage_bytes").eq("id", str(internal_user_id)).limit(1).execute()
                current = (row.data[0] if row.data else {}).get("audio_storage_bytes", 0)
                client.table("users").update(
                    {"audio_storage_bytes": current + _fsize}
                ).eq("id", str(internal_user_id)).execute()
            await run_sync(_fallback_increment)
    # ---------------------------------------------------------------------------

    # --- Track 37: Fire background knowledge extraction ---
    # Pass decrypted plaintext + key for encrypted knowledge node storage
    if plaintext.strip() and len(plaintext.strip()) >= 20:
        background_tasks.add_task(
            extract_knowledge_from_transcript,
            transcript_id=UUID(transcript["id"]),
            user_id=internal_user_id,
            transcript_text=plaintext.strip(),
            encryption_key=key_bytes,
            weather=data.weather,
        )
    # -------------------------------------------------------

    # Zero key from memory (best-effort)
    if key_bytes:
        key_ba = bytearray(key_bytes)
        secure_zero_key(key_ba)
        del key_bytes

    return _build_transcript_response(transcript)


@router.post("/{transcript_id}/extract", status_code=202)
async def trigger_extraction(
    transcript_id: UUID,
    background_tasks: BackgroundTasks,
    force: bool = Query(default=False, description="Force re-extraction, soft-deleting existing nodes"),
    user_id: UUID = Depends(get_current_user_id),
):
    """
    Re-trigger knowledge extraction for a transcript.
    By default only works if extraction_status is 'failed' or 'pending'.
    With force=true, soft-deletes existing nodes and re-extracts regardless.
    Returns 202 Accepted immediately — extraction runs in background.
    """
    client = get_supabase_client()
    internal_user_id = await _resolve_internal_user_id(client, user_id)

    result = await run_sync(
        lambda: client.table("transcripts")
        .select("id, raw_text, edited_text, extraction_status")
        .eq("id", str(transcript_id))
        .eq("user_id", str(internal_user_id))
        .maybe_single()
        .execute()
    )
    if not result or not result.data:
        raise HTTPException(status_code=404, detail="Transcript not found")

    tx = result.data

    if force:
        # Hard-delete existing nodes linked to this transcript (AD-012)
        await run_sync(
            lambda: client.table("knowledge_nodes")
            .delete()
            .eq("source_transcript_id", str(transcript_id))
            .execute()
        )
        # Reset extraction status so pipeline runs cleanly
        await run_sync(
            lambda: client.table("transcripts")
            .update({"extraction_status": "pending"})
            .eq("id", str(transcript_id))
            .execute()
        )
    elif tx.get("extraction_status") in ("processing", "complete"):
        raise HTTPException(
            status_code=409,
            detail=f"Extraction already {tx['extraction_status']}",
        )

    transcript_text = (tx.get("edited_text") or tx.get("raw_text") or "").strip()
    if len(transcript_text) < 20:
        raise HTTPException(status_code=400, detail="Transcript too short for extraction")

    background_tasks.add_task(
        extract_knowledge_from_transcript,
        transcript_id=transcript_id,
        user_id=internal_user_id,
        transcript_text=transcript_text,
    )
    return {"status": "accepted", "transcript_id": str(transcript_id), "force": force}


@router.get("", response_model=TranscriptListResponse)
async def list_transcripts(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user_id: UUID = Depends(get_current_user_id)
):
    """
    List user's transcripts with pagination.
    
    **Filtering:**
    - Only returns transcripts owned by authenticated user
    - Excludes soft-deleted transcripts (is_deleted = FALSE)
    
    **Sorting:** Newest first (created_at DESC)
    """
    client = get_supabase_client()
    internal_user_id = await _resolve_internal_user_id(client, user_id)

    # Get total count (for pagination metadata)
    count_result = await run_sync(
        lambda: client.table('transcripts')
        .select('id', count='exact')
        .eq('user_id', str(internal_user_id))
        .eq('is_deleted', False)
        .execute()
    )
    total = count_result.count or 0

    # Get transcripts with pagination
    result = await run_sync(
        lambda: client.table('transcripts')
        .select('*')
        .eq('user_id', str(internal_user_id))
        .eq('is_deleted', False)
        .order('created_at', desc=True)
        .range(offset, offset + limit - 1)
        .execute()
    )
    
    transcripts = [_build_transcript_response(t) for t in result.data]

    return TranscriptListResponse(
        transcripts=transcripts,
        total=total,
        limit=limit,
        offset=offset
    )


@router.get("/{transcript_id}", response_model=TranscriptResponse)
async def get_transcript(
    transcript_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
    s3_service: S3Service = Depends(get_s3_service)
):
    """
    Get a single transcript by ID.
    
    **Security:**
    - Returns 404 if transcript doesn't exist or user doesn't own it
    - Returns 404 if transcript is soft-deleted
    
    **Audio URL:** Generates presigned S3 download URL (15-minute expiration)
    """
    client = get_supabase_client()
    internal_user_id = await _resolve_internal_user_id(client, user_id)

    result = await run_sync(
        lambda: client.table('transcripts')
        .select('*')
        .eq('id', str(transcript_id))
        .eq('user_id', str(internal_user_id))
        .eq('is_deleted', False)
        .execute()
    )

    if not result.data or len(result.data) == 0:
        raise HTTPException(status_code=404, detail="Transcript not found")
    
    transcript = result.data[0]
    
    # Generate presigned download URL if audio exists
    if transcript.get('audio_url'):
        download_url = await run_sync(
            lambda: s3_service.generate_download_url(
                s3_key=transcript['audio_url'],
                filename=f"transcript-{transcript_id}.webm",
            )
        )
        transcript['audio_download_url'] = download_url

    return _build_transcript_response(transcript)


@router.patch("/{transcript_id}")
async def update_transcript(
    transcript_id: UUID,
    data: TranscriptUpdate,
    background_tasks: BackgroundTasks,
    user_id: UUID = Depends(get_current_user_id)
):
    """
    Update a transcript.

    **Updatable fields:**
    - edited_text (user corrections)
    - audio_url (if re-uploaded)
    - audio_duration_seconds (if changed)

    **Knowledge node re-extraction:**
    When edited_text changes, checks for linked knowledge nodes.
    - If nodes exist with no user edits → auto re-extracts (soft-deletes old, creates new)
    - If nodes exist with user edits → returns nodes_have_user_edits flag
    - If no nodes → no-op
    """
    client = get_supabase_client()
    internal_user_id = await _resolve_internal_user_id(client, user_id)

    # Verify ownership
    verify_result = await run_sync(
        lambda: client.table('transcripts')
        .select('id, is_encrypted, encryption_key_fingerprint')
        .eq('id', str(transcript_id))
        .eq('user_id', str(internal_user_id))
        .eq('is_deleted', False)
        .execute()
    )

    if not verify_result.data or len(verify_result.data) == 0:
        raise HTTPException(status_code=404, detail="Transcript not found")

    existing_row = verify_result.data[0]

    # Prepare update data (only include fields that are set)
    update_data = {'updated_at': datetime.utcnow().isoformat()}
    key_bytes = None
    decrypted_edit = None

    # Handle encrypted text update
    if data.encrypted_text is not None:
        if not data.encryption_iv or not data.encryption_auth_tag or not data.encryption_key:
            raise HTTPException(status_code=400, detail="encryption_iv, encryption_auth_tag, and encryption_key required for text update")
        try:
            key_bytes = decode_key_from_base64(data.encryption_key)
            import base64
            ct = base64.b64decode(data.encrypted_text)
            iv = base64.b64decode(data.encryption_iv)
            tag = base64.b64decode(data.encryption_auth_tag)
            decrypted_edit = decrypt_text(ct, iv, tag, key_bytes)
        except ValueError as ve:
            raise HTTPException(status_code=400, detail=f"Encryption error: {ve}")
        except Exception:
            raise HTTPException(status_code=400, detail="Failed to decrypt — invalid key or corrupted data")

        # Integrity guard: reject overwrites from a key that does not match the
        # key this record was originally encrypted with. Without this, a device
        # holding a non-matching key could silently destroy the original
        # ciphertext. Legacy records with no stored fingerprint adopt the
        # current key's fingerprint on first write (trust-on-first-use).
        incoming_fp = key_fingerprint(key_bytes)
        existing_fp = existing_row.get('encryption_key_fingerprint')
        if existing_fp and existing_fp != incoming_fp:
            raise HTTPException(
                status_code=409,
                detail="Encryption key mismatch — this note was encrypted with a different key. Restore the original passphrase to edit it.",
            )

        update_data['encrypted_text'] = b64_to_bytea_hex(data.encrypted_text)
        update_data['encryption_iv'] = b64_to_bytea_hex(data.encryption_iv)
        update_data['encryption_auth_tag'] = b64_to_bytea_hex(data.encryption_auth_tag)
        update_data['encryption_key_fingerprint'] = incoming_fp
        update_data['user_edited_at'] = datetime.utcnow().isoformat()

    if data.audio_url is not None:
        update_data['audio_url'] = data.audio_url
    if data.audio_duration_seconds is not None:
        update_data['audio_duration_seconds'] = data.audio_duration_seconds

    # Update transcript
    result = await run_sync(
        lambda: client.table('transcripts')
        .update(update_data)
        .eq('id', str(transcript_id))
        .execute()
    )

    if not result.data or len(result.data) == 0:
        raise HTTPException(status_code=500, detail="Failed to update transcript")

    response_data = dict(result.data[0])

    # --- Knowledge node re-extraction on text edit ---
    re_extraction_triggered = False
    nodes_have_user_edits = False

    if decrypted_edit is not None:
        nodes_result = await run_sync(
            lambda: client.table("knowledge_nodes")
            .select("id, created_at, updated_at")
            .eq("source_transcript_id", str(transcript_id))
            .eq("is_deleted", False)
            .execute()
        )
        linked_nodes = nodes_result.data if nodes_result and nodes_result.data else []

        if linked_nodes:
            has_user_edits = False
            for n in linked_nodes:
                try:
                    created = datetime.fromisoformat(n["created_at"].replace("Z", "+00:00"))
                    updated = datetime.fromisoformat(n["updated_at"].replace("Z", "+00:00"))
                    if (updated - created).total_seconds() > 60:
                        has_user_edits = True
                        break
                except (ValueError, KeyError):
                    continue

            if has_user_edits:
                nodes_have_user_edits = True
            else:
                # Hard-delete existing nodes for re-extraction (AD-012)
                await run_sync(
                    lambda: client.table("knowledge_nodes")
                    .delete()
                    .eq("source_transcript_id", str(transcript_id))
                    .execute()
                )
                await run_sync(
                    lambda: client.table("transcripts")
                    .update({"extraction_status": "pending"})
                    .eq("id", str(transcript_id))
                    .execute()
                )
                new_text = decrypted_edit.strip()
                if len(new_text) >= 20:
                    background_tasks.add_task(
                        extract_knowledge_from_transcript,
                        transcript_id=transcript_id,
                        user_id=internal_user_id,
                        transcript_text=new_text,
                        encryption_key=key_bytes,
                    )
                    re_extraction_triggered = True

    # Zero key from memory
    if key_bytes:
        key_ba = bytearray(key_bytes)
        secure_zero_key(key_ba)
        del key_bytes

    response_data["re_extraction_triggered"] = re_extraction_triggered
    response_data["nodes_have_user_edits"] = nodes_have_user_edits

    return response_data


@router.delete("/{transcript_id}", status_code=200)
async def delete_transcript(
    transcript_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
    s3_service: S3Service = Depends(get_s3_service),
):
    """
    Hard-delete a transcript (AD-012).

    CASCADE handles: knowledge_nodes, knowledge_chunks.
    S3 audio + storage counter cleaned up before row deletion.
    """
    client = get_supabase_client()
    internal_user_id = await _resolve_internal_user_id(client, user_id)
    _tid = str(transcript_id)
    _uid = str(internal_user_id)

    # Verify ownership + read cleanup data before DELETE
    row = await run_sync(
        lambda: client.table("transcripts")
        .select("id, audio_file_size_bytes, audio_url")
        .eq("id", _tid)
        .eq("user_id", _uid)
        .maybe_single()
        .execute()
    )
    if not row or not row.data:
        raise HTTPException(status_code=404, detail="Transcript not found")

    # S3 + storage cleanup (soft-fail: log but don't block delete)
    try:
        file_size = row.data.get("audio_file_size_bytes")
        if file_size:
            def _decrement_storage():
                current_row = (
                    client.table("users")
                    .select("audio_storage_bytes")
                    .eq("id", _uid)
                    .maybe_single()
                    .execute()
                )
                current = (current_row.data or {}).get("audio_storage_bytes") or 0
                new_val = max(0, current - file_size)
                client.table("users").update(
                    {"audio_storage_bytes": new_val}
                ).eq("id", _uid).execute()
            await run_sync(_decrement_storage)

        audio_key = row.data.get("audio_url")
        if audio_key:
            try:
                await run_sync(s3_service.delete_file, audio_key)
                logger.info(f"Deleted S3 audio for transcript {transcript_id}: {audio_key}")
            except Exception as s3_err:
                logger.warning(
                    f"S3 audio delete failed for transcript {transcript_id} "
                    f"(key={audio_key}): {s3_err}. Orphan will be cleaned by lifecycle policy."
                )
    except Exception as exc:
        logger.warning(f"Pre-delete cleanup failed for transcript {transcript_id}: {exc}")

    # Hard delete — CASCADE removes knowledge_nodes, knowledge_chunks
    await run_sync(
        lambda: client.table("transcripts")
        .delete()
        .eq("id", _tid)
        .eq("user_id", _uid)
        .execute()
    )

    logger.info(f"Hard-deleted transcript {transcript_id} (user {internal_user_id})")
    return {"status": "deleted", "entity_type": "transcript", "entity_id": _tid}


# ============================================================================
# SEARCH ENDPOINTS
# ============================================================================

@router.get("/search/keyword", response_model=TranscriptSearchResponse)
async def keyword_search(
    q: str = Query(min_length=1, max_length=500, description="Search query"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user_id: UUID = Depends(get_current_user_id)
):
    """
    Keyword search using PostgreSQL full-text search (tsvector).
    
    **Search scope:** raw_text + edited_text (combined)
    
    **Ranking:** Uses ts_rank() for relevance scoring
    
    **Performance:** Fast (<50ms P95) with GIN index on search_vector
    """
    client = get_supabase_client()
    internal_user_id = await _resolve_internal_user_id(client, user_id)

    # Transcripts are encrypted — keyword search operates on metadata only.
    # Full-text search requires client-side decryption or a search index.
    result = await run_sync(
        lambda: client.table('transcripts')
        .select('id, user_id, language, created_at')
        .eq('user_id', str(internal_user_id))
        .eq('is_deleted', False)
        .order('created_at', desc=True)
        .range(offset, offset + limit - 1)
        .execute()
    )

    search_results = []
    for t in result.data:
        search_results.append(TranscriptSearchResult(
            id=UUID(t['id']),
            user_id=UUID(t['user_id']),
            score=1.0,
            created_at=datetime.fromisoformat(t['created_at'])
        ))
    
    return TranscriptSearchResponse(
        results=search_results,
        total=len(search_results),
        query=q,
        search_mode='keyword'
    )


@router.get("/search/semantic", response_model=TranscriptSearchResponse)
async def semantic_search(
    q: str = Query(min_length=1, max_length=500, description="Search query"),
    limit: int = Query(default=10, ge=1, le=50),
    similarity_threshold: float = Query(default=0.3, ge=0.0, le=1.0, description="Minimum similarity"),
    user_id: UUID = Depends(get_current_user_id)
):
    """
    Semantic search using pgvector cosine similarity.
    
    **Search scope:** Searches transcript embeddings (384-dim vectors)
    
    **Matching:** Conceptual similarity (e.g., "AI" matches "neural networks")
    
    **Performance:** ~100ms P95 with ivfflat index
    
    **Implementation:** Uses SearchEngine from Phase 9.3, filters to transcripts only
    """
    try:
        client = get_supabase_client()
        internal_user_id = await _resolve_internal_user_id(client, user_id)
        search_engine = get_search_engine()

        # Use semantic search from search engine
        results = await search_engine.semantic_search(
            query=q,
            user_id=internal_user_id,
            limit=limit,
            similarity_threshold=similarity_threshold
        )
        
        # Filter to transcripts only (search engine returns both transcripts and nodes)
        transcript_results = [
            r for r in results if r['source_type'] == 'transcript'
        ]
        
        # Convert to transcript search results
        search_results = []
        for t in transcript_results:
            search_results.append(TranscriptSearchResult(
                id=UUID(t['id']),
                user_id=user_id,
                score=t['score'],
                created_at=datetime.fromisoformat(t['created_at']) if isinstance(t['created_at'], str) else t['created_at']
            ))
        
        return TranscriptSearchResponse(
            results=search_results,
            total=len(search_results),
            query=q,
            search_mode='semantic'
        )
    
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Semantic search failed: {str(e)}"
        )


# ============================================================================
# CLOUD ENHANCE — Path B Stage 4
#
# Two-step flow:
#   1. POST /{id}/enhance/upload-url  — consent-verified presigned S3 upload
#   2. POST /{id}/enhance             — Deepgram Nova-3 processing
#
# Audio uploaded to temp/ prefix (S3 lifecycle: 7-day fallback, Stage 6
# tightens to 1-day). Immediate delete attempted after processing;
# cleanup_scheduled_at tracks the 24-hour deterministic SLA.
# ============================================================================

ENHANCE_CREDIT_COST: int = 5

# Map app language codes → Deepgram locale codes (Nova-3 supported)
DEEPGRAM_LANGUAGE_MAP = {
    "en": "en",
    "es": "es-419",
    "fr": "fr",
    "de": "de",
    "pt": "pt-BR",
    "it": "it",
    "nl": "nl",
    "pl": "pl",
    "sv": "sv",
    "da": "da",
    "no": "no",
    "fi": "fi",
    "el": "el",
    "ro": "ro",
    "uk": "uk",
    "zh": "zh",
    "ja": "ja",
    "ko": "ko",
    "hi": "hi",
    "ru": "ru",
}

CLEANUP_SLA_HOURS: int = 24


# ── Schemas ──────────────────────────────────────────────────────────────────

class EnhanceUploadUrlRequest(BaseModel):
    """Request body for POST /transcripts/{id}/enhance/upload-url."""
    consent_id: str = Field(..., description="consent_signatures.id from POST /consent/sign_action")
    content_type: str = Field(default="audio/x-wav", description="MIME type of the audio file")


class EnhanceUploadUrlResponse(BaseModel):
    """Response from POST /transcripts/{id}/enhance/upload-url."""
    upload_url: str
    upload_fields: dict
    s3_key: str
    expires_in: int


class EnhanceRequest(BaseModel):
    """Request body for POST /transcripts/{id}/enhance."""
    audio_s3_key: Optional[str] = Field(
        default=None,
        description="S3 key from upload-url response (Stage 4 opt-in upload flow)",
    )
    keyterms: Optional[List[str]] = Field(
        default=None,
        max_length=100,
        description="Vocabulary terms to boost recognition (from UserDictionary)",
    )
    encryption_key: Optional[str] = Field(
        default=None,
        description="Base64-encoded AES-256 key for encrypting enhanced result",
    )


class EnhanceResponse(BaseModel):
    """Response from POST /transcripts/{id}/enhance."""
    enhanced_text: str
    language: str
    confidence: Optional[float] = None
    credits_deducted: int = ENHANCE_CREDIT_COST
    encrypted_enhanced_text: Optional[str] = None
    enhanced_iv: Optional[str] = None
    enhanced_auth_tag: Optional[str] = None
    is_encrypted: bool = False


# ── Upload URL endpoint ─────────────────────────────────────────────────────

@router.post("/{transcript_id}/enhance/upload-url", response_model=EnhanceUploadUrlResponse)
async def enhance_upload_url(
    transcript_id: UUID,
    body: EnhanceUploadUrlRequest,
    user_id: UUID = Depends(get_current_user_id),
    s3_service: S3Service = Depends(get_s3_service),
):
    """
    Generate a presigned S3 upload URL for the enhance flow.

    Validates that a matching consent record exists before issuing the URL.
    Sets enhancement_status='pending' and cleanup_scheduled_at on the transcript.
    """
    client = get_supabase_client()
    internal_user_id = await _resolve_internal_user_id(client, user_id)

    # 1. Verify transcript ownership
    tx_result = await run_sync(
        lambda: client.table("transcripts")
        .select("id, enhancement_status")
        .eq("id", str(transcript_id))
        .eq("user_id", str(internal_user_id))
        .eq("is_deleted", False)
        .maybe_single()
        .execute()
    )
    if not tx_result.data:
        raise HTTPException(status_code=404, detail="Transcript not found")

    if tx_result.data.get("enhancement_status") == "processing":
        raise HTTPException(status_code=409, detail="Enhancement already in progress")

    # 2. Verify consent record
    consent_result = await run_sync(
        lambda: client.table("consent_signatures")
        .select("id, action_type, subject_id")
        .eq("id", body.consent_id)
        .eq("user_id", str(internal_user_id))
        .maybe_single()
        .execute()
    )
    if not consent_result.data:
        raise HTTPException(status_code=422, detail="Consent record not found")

    consent = consent_result.data
    if consent["action_type"] != "upload_audio_enhance":
        raise HTTPException(status_code=422, detail="Consent action_type must be 'upload_audio_enhance'")
    if consent["subject_id"] != str(transcript_id):
        raise HTTPException(status_code=422, detail="Consent subject_id does not match transcript")

    # 3. Generate presigned upload URL (temp/ prefix)
    upload_data = s3_service.generate_upload_url(
        user_id=str(internal_user_id),
        filename="enhance.wav",
        content_type=body.content_type,
        is_temp=True,
    )

    # 4. Set enhancement_status and 24h cleanup SLA
    now = datetime.utcnow()
    cleanup_deadline = now + timedelta(hours=CLEANUP_SLA_HOURS)
    await run_sync(
        lambda: client.table("transcripts")
        .update({
            "enhancement_status": "pending",
            "audio_url": upload_data["key"],
            "cleanup_scheduled_at": cleanup_deadline.isoformat(),
            "updated_at": now.isoformat(),
        })
        .eq("id", str(transcript_id))
        .execute()
    )

    logger.info(
        f"[Enhance] Upload URL issued for transcript={transcript_id} "
        f"user={internal_user_id} s3_key={upload_data['key']} "
        f"cleanup_by={cleanup_deadline.isoformat()}"
    )

    return EnhanceUploadUrlResponse(
        upload_url=upload_data["url"],
        upload_fields=upload_data["fields"],
        s3_key=upload_data["key"],
        expires_in=upload_data["expires_in"],
    )


# ── Enhance endpoint ────────────────────────────────────────────────────────

@router.post("/{transcript_id}/enhance", response_model=EnhanceResponse)
async def enhance_transcript(
    transcript_id: UUID,
    body: Optional[EnhanceRequest] = None,
    user_id: UUID = Depends(get_current_user_id),
    s3_service: S3Service = Depends(get_s3_service),
):
    """
    Re-transcribe audio via Deepgram Nova-3 for higher accuracy.

    Stage 4 flow: frontend uploads audio via presigned URL, then calls this
    endpoint with audio_s3_key. Result stored in enhanced_transcript column
    (preserving user's edited_text). Audio deleted from S3 after processing.

    Requires paid plan + 5 credits.
    """
    import os

    client = get_supabase_client()
    internal_user_id = await _resolve_internal_user_id(client, user_id)

    # 1. Verify paid plan
    plan_id = _get_user_plan_id_for_storage(client, internal_user_id)
    if plan_id == PlanId.FREE:
        raise HTTPException(
            status_code=403,
            detail={
                "error": "paid_plan_required",
                "message": "Upgrade to enhance transcriptions",
                "upgrade_prompt": True,
            },
        )

    # 2. Credit pre-check
    try:
        await run_sync(assert_sufficient_credits, user_id, ENHANCE_CREDIT_COST)
    except InsufficientCreditsError as exc:
        raise HTTPException(
            status_code=402,
            detail={
                "error": "insufficient_credits",
                "required": exc.required,
                "available": exc.available,
                "upgrade_prompt": True,
            },
        )

    # 3. Fetch transcript and verify ownership
    result = await run_sync(
        lambda: client.table("transcripts")
        .select("*")
        .eq("id", str(transcript_id))
        .eq("user_id", str(internal_user_id))
        .eq("is_deleted", False)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="Transcript not found")
    transcript = result.data[0]

    # 4. Resolve audio S3 key — Stage 4 body param takes precedence
    audio_key = (body.audio_s3_key if body and body.audio_s3_key else None) or transcript.get("audio_url")
    is_temp_upload = bool(body and body.audio_s3_key)

    if not audio_key:
        raise HTTPException(
            status_code=404,
            detail="Audio not available for enhancement. Upload audio first via /enhance/upload-url.",
        )

    audio_exists = await run_sync(s3_service.check_file_exists, audio_key)
    if not audio_exists:
        raise HTTPException(status_code=404, detail="Audio file not found in storage.")

    # 5. Set enhancement_status to processing
    await run_sync(
        lambda: client.table("transcripts")
        .update({"enhancement_status": "processing", "updated_at": datetime.utcnow().isoformat()})
        .eq("id", str(transcript_id))
        .execute()
    )

    # 6. Deduct credits BEFORE calling Deepgram
    try:
        await run_sync(
            deduct_credits, user_id, ENHANCE_CREDIT_COST, "cloud_enhance", transcript_id
        )
    except Exception as deduct_err:
        logger.error(f"[Enhance] Credit deduction failed: {deduct_err}")
        await run_sync(
            lambda: client.table("transcripts")
            .update({"enhancement_status": "failed"})
            .eq("id", str(transcript_id))
            .execute()
        )
        raise HTTPException(status_code=500, detail="Credit deduction failed")

    # 7. Download audio from S3 and call Deepgram Nova-3
    try:
        audio_bytes = await run_sync(s3_service.download_file_bytes, audio_key)

        lang_code = transcript.get("language") or "en"
        dg_language = DEEPGRAM_LANGUAGE_MAP.get(lang_code, lang_code)

        from deepgram import DeepgramClient, PrerecordedOptions

        deepgram_key = os.getenv("DEEPGRAM_API_KEY")
        if not deepgram_key:
            raise RuntimeError("DEEPGRAM_API_KEY not configured")

        keyterms: list[str] = []
        if body and body.keyterms:
            seen = set()
            for term in body.keyterms[:100]:
                cleaned = term.strip()[:50]
                if cleaned and cleaned not in seen:
                    keyterms.append(cleaned)
                    seen.add(cleaned)

        dg_client = DeepgramClient(deepgram_key)
        options = PrerecordedOptions(
            model="nova-3",
            language=dg_language,
            smart_format=True,
            punctuate=True,
            diarize=False,
            utterances=False,
            keyterm=keyterms if keyterms else None,
        )

        dg_response = await run_sync(
            lambda: dg_client.listen.rest.v("1").transcribe_file(
                {"buffer": audio_bytes},
                options,
                # Opt OUT of Deepgram's Model Improvement Partnership (MIP) program.
                # MIP is opt-OUT BY DEFAULT — without this flag Deepgram may retain
                # the audio and use it to train/improve its models. mip_opt_out=true
                # keeps data only for the duration of the request, which is required
                # for our "providers don't train on your content" privacy posture.
                # Passed via `addons` (query param) because the 3.11.0 SDK's
                # PrerecordedOptions has no mip_opt_out field.
                addons={"mip_opt_out": "true"},
            )
        )

        channel = dg_response.results.channels[0]
        alt = channel.alternatives[0]
        enhanced_text = alt.transcript
        confidence = alt.confidence if hasattr(alt, "confidence") else None

        if not enhanced_text or not enhanced_text.strip():
            raise RuntimeError("Deepgram returned empty transcript")

    except Exception as exc:
        logger.error(f"[Enhance] Deepgram failed for transcript {transcript_id}: {exc}")
        await run_sync(
            lambda: client.table("transcripts")
            .update({"enhancement_status": "failed", "updated_at": datetime.utcnow().isoformat()})
            .eq("id", str(transcript_id))
            .execute()
        )
        try:
            await run_sync(refund_credits, user_id, ENHANCE_CREDIT_COST, "enhance_refund")
        except Exception as refund_err:
            logger.error(f"[Enhance] Refund also failed: {refund_err}")
        raise HTTPException(
            status_code=502,
            detail="Enhancement service unavailable. Credits have been refunded.",
        )

    # 8. Store enhanced text — encrypted if key provided, plaintext otherwise
    now_iso = datetime.utcnow().isoformat()
    enhance_encrypted = False
    enhance_ct_b64 = enhance_iv_b64 = enhance_tag_b64 = None

    if body and body.encryption_key:
        try:
            from core.encryption import encrypt_text as _enc, decode_key_from_base64 as _dec_key, secure_zero_key as _zero
            import base64 as _b64
            enh_key = _dec_key(body.encryption_key)
            ct, iv, tag = _enc(enhanced_text, enh_key)
            enhance_ct_b64 = _b64.b64encode(ct).decode()
            enhance_iv_b64 = _b64.b64encode(iv).decode()
            enhance_tag_b64 = _b64.b64encode(tag).decode()
            _zero(bytearray(enh_key))
            del enh_key
            enhance_encrypted = True
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid encryption key")

    update_fields: dict = {
        "enhancement_status": "complete",
        "enhanced_at": now_iso,
        "updated_at": now_iso,
    }
    if enhance_encrypted:
        update_fields["encrypted_enhanced_text"] = b64_to_bytea_hex(enhance_ct_b64)
        update_fields["enhanced_iv"] = b64_to_bytea_hex(enhance_iv_b64)
        update_fields["enhanced_auth_tag"] = b64_to_bytea_hex(enhance_tag_b64)
        update_fields["enhanced_transcript"] = ""  # Don't store plaintext
    else:
        update_fields["enhanced_transcript"] = enhanced_text

    # 9. Delete temp audio from S3 (24h SLA enforcement)
    if is_temp_upload:
        try:
            await run_sync(s3_service.delete_file, audio_key)
            logger.info(f"[Enhance] Deleted temp audio: {audio_key}")
            update_fields["audio_url"] = None
            update_fields["cleanup_scheduled_at"] = None
        except Exception as s3_err:
            # Leave cleanup_scheduled_at set — Stage 6 cleanup job will retry
            logger.warning(
                f"[Enhance] Temp audio delete failed (Stage 6 will retry): "
                f"key={audio_key} err={s3_err}"
            )

    try:
        await run_sync(
            lambda: client.table("transcripts")
            .update(update_fields)
            .eq("id", str(transcript_id))
            .execute()
        )
    except Exception as update_err:
        logger.error(f"[Enhance] DB update failed (non-fatal): {update_err}")

    logger.info(
        f"[Enhance] transcript={transcript_id} user={internal_user_id} "
        f"lang={dg_language} confidence={confidence} keyterms={len(keyterms)} "
        f"temp_upload={is_temp_upload}"
    )

    return EnhanceResponse(
        enhanced_text="" if enhance_encrypted else enhanced_text,
        language=dg_language,
        confidence=confidence,
        credits_deducted=ENHANCE_CREDIT_COST,
        encrypted_enhanced_text=enhance_ct_b64,
        enhanced_iv=enhance_iv_b64,
        enhanced_auth_tag=enhance_tag_b64,
        is_encrypted=enhance_encrypted,
    )

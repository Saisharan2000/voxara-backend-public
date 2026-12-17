"""
Lexi Chat Router -- Phase 21.0 Base Lexi + Track 43 Model Tiering.

POST /lexi/chat:
  - conversation_history support (last 6 turns sent to LLM)
  - speech_text <= 120 words, TTS-optimised
  - 2-credit deduction per query (bundled STT + LLM; TTS is device-side free)
  - Track 43: Free users blocked (403), per-tier model routing, monthly quota
  - 402 on insufficient credits
  - Groq LLM transcript correction before knowledge search (context-aware ASR fix)
"""
import asyncio
import logging
import os
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from api.billing.credit_guard import (
    InsufficientCreditsError,
    _resolve_internal_user_id,
)
from api.dependencies import get_current_user_id
from api.entitlements.models import PlanId
from auth.client import get_supabase_admin
from core.config.llm_config import get_model_routing
from core.database.async_utils import run_sync

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/lexi", tags=["lexi"])

LEXI_CREDIT_COST: int = 2

# Track 43: Per-plan Lexi monthly limits (None = unlimited)
LEXI_MONTHLY_LIMITS: dict[PlanId, Optional[int]] = {
    PlanId.FREE:             30,  # CP2 free-for-all: loose monthly cap (TUNABLE) + 50 via mailing-list opt-in
    PlanId.STUDENT:          50,
    PlanId.PROFESSIONAL:     500,
    PlanId.POWER:            750,
    PlanId.POWER_UNLIMITED:  None,  # Unlimited (daily cap only)
}

LEXI_DAILY_LIMITS: dict[PlanId, Optional[int]] = {
    PlanId.POWER_UNLIMITED:  100,   # Fair-use soft cap
}


# ---------------------------------------------------------------------------
# Request / Response Models
# ---------------------------------------------------------------------------


class ConversationTurn(BaseModel):
    """A single turn in the Lexi conversation history."""

    role: str = Field(..., description="'user' or 'assistant'")
    message: str = Field(..., description="Turn content")


class LexiChatRequest(BaseModel):
    """Request body for POST /lexi/chat."""

    message: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description="User's spoken query (transcribed by frontend STT)",
    )
    conversation_history: list[ConversationTurn] = Field(
        default_factory=list,
        description="Previous turns -- last 6 are forwarded to LLM; older are dropped",
    )
    session_id: Optional[str] = Field(
        None,
        description="Optional session ID for continuity tracking",
    )
    language: Optional[str] = Field(
        "en",
        description="ISO 639-1 language code from user's language setting",
    )
    encryption_key: Optional[str] = Field(
        None,
        description="Base64-encoded 32-byte AES-256 key for decrypting knowledge nodes (zeroed after use)",
    )

    class Config:
        json_schema_extra = {
            "example": {
                "message": "Summarise my notes from last Tuesday",
                "conversation_history": [
                    {"role": "user", "message": "What did I cover this week?"},
                    {"role": "assistant", "message": "You covered Python decorators and database indexing."},
                ],
            }
        }


class LexiChatResponse(BaseModel):
    """Response from POST /lexi/chat."""

    speech_text: str = Field(
        ...,
        description="<= 120 words, TTS-optimised (no markdown, natural spoken cadence)",
    )
    display_text: str = Field(
        ...,
        description="Full response with formatting for the conversation bubble",
    )
    credits_used: int = Field(
        ...,
        description="Credits deducted -- always 2 for a Lexi query",
    )
    sources: list = Field(
        default_factory=list,
        description="Notes Lexi drew from: [{id, title, created_at, source_type}] (may be empty)",
    )


# ---------------------------------------------------------------------------
# Helpers (named functions so tests can patch them)
# ---------------------------------------------------------------------------


def _truncate_to_words(text: str, max_words: int = 120) -> str:
    """Return text truncated to max_words words; appends '...' if truncated."""
    words = text.split()
    if len(words) <= max_words:
        return text
    return " ".join(words[:max_words]) + "..."


def _get_plan_id(user_id: UUID) -> PlanId:
    """
    Return the user's current PlanId enum.

    Returns PlanId.FREE on any error so Free-tier block is applied conservatively.
    """
    try:
        supabase = get_supabase_admin()
        internal_id = _resolve_internal_user_id(supabase, user_id)
        if internal_id is None:
            return PlanId.FREE
        resp = (
            supabase.table("user_profiles")
            .select("plan_type")
            .eq("user_id", str(internal_id))
            .limit(1)
            .execute()
        )
        if resp and resp.data:
            plan_str = resp.data[0].get("plan_type", "free") or "free"
            try:
                return PlanId(plan_str)
            except ValueError:
                return PlanId.FREE
    except Exception as exc:
        logger.warning(
            f"Could not fetch plan for user {user_id}: {exc} -- defaulting to FREE"
        )
    return PlanId.FREE


def _consume_lexi_quota(internal_user_id: str, plan_id: PlanId) -> tuple[bool, int, Optional[int]]:
    """
    ATOMICALLY reserve one Lexi query against the monthly quota — this closes the
    old check-then-increment TOCTOU race (concurrent requests could read the same
    stale count and all slip past the cap). Also enforces the POWER_UNLIMITED
    daily fair-use cap (soft, read-only).

    Returns (allowed, used, limit). When allowed, the slot is ALREADY CONSUMED —
    the caller MUST refund via _refund_lexi_usage() if a downstream step fails.
    """
    from datetime import datetime, timezone

    monthly_limit = LEXI_MONTHLY_LIMITS.get(plan_id, 0)
    period = datetime.now(timezone.utc).strftime("%Y-%m")
    supabase = get_supabase_admin()

    # CP2 +50 mailing-list bonus: active subscriber (opted in AND not unsubscribed)
    # gets +50 to their monthly cap. Skipped for unlimited plans (limit is None) and
    # any plan whose base limit isn't a positive int. ONE indexed query by user_id.
    if isinstance(monthly_limit, int) and monthly_limit is not None:
        try:
            sub_resp = (
                supabase.table("mailing_list_subscribers")
                .select("opted_in_at")
                .eq("user_id", internal_user_id)
                .is_("unsubscribed_at", "null")
                .not_.is_("opted_in_at", "null")
                .limit(1)
                .execute()
            )
            if sub_resp and sub_resp.data:
                monthly_limit += 50
        except Exception as exc:
            # Fail open on the bonus lookup — never block a real query over a perk check.
            logger.warning(f"Lexi mailing-list bonus lookup failed (non-blocking): {exc}")

    # Daily fair-use cap (POWER_UNLIMITED only) — soft, read-only check.
    daily_limit = LEXI_DAILY_LIMITS.get(plan_id)
    if daily_limit is not None:
        today_start = (
            datetime.now(timezone.utc)
            .replace(hour=0, minute=0, second=0, microsecond=0)
            .isoformat()
        )
        daily_resp = (
            supabase.table("usage_events")
            .select("event_id", count="exact")
            .eq("user_id", internal_user_id)
            .eq("event_type", "lexi_query")
            .gte("created_at", today_start)
            .execute()
        )
        daily_count = daily_resp.count if daily_resp.count is not None else 0
        if daily_count >= daily_limit:
            return False, daily_count, daily_limit

    # Atomic monthly consume (reserve a slot under a row lock). -1 => over cap.
    resp = supabase.rpc(
        "consume_lexi_quota",
        {"p_user_id": internal_user_id, "p_period": period, "p_limit": monthly_limit},
    ).execute()
    # In prod the RPC always returns an int (>=0 consumed, -1 over cap). A non-int
    # only happens with a malformed/mocked client → fail OPEN (matching the prior
    # non-blocking quota behavior) rather than spuriously rejecting a real user.
    if isinstance(resp.data, int):
        if resp.data < 0:
            return False, (monthly_limit or 0), monthly_limit
        return True, resp.data, monthly_limit
    return True, 0, monthly_limit


def _refund_lexi_usage(internal_user_id: str) -> None:
    """Refund one consumed monthly slot when a downstream step fails after consume."""
    from datetime import datetime, timezone

    period = datetime.now(timezone.utc).strftime("%Y-%m")
    try:
        get_supabase_admin().rpc(
            "refund_lexi_usage",
            {"p_user_id": internal_user_id, "p_period": period},
        ).execute()
    except Exception as exc:
        logger.warning(f"Lexi quota refund failed (non-fatal): {exc}")


def _resolve_model_for_plan(plan_id: PlanId) -> Optional[tuple]:
    """
    Return (provider, model_name) for the given plan, or None if no Lexi access.
    """
    routing = get_model_routing()
    return routing.get(plan_id)


async def _llm_chat(
    provider_name: str,
    model_name: str,
    messages: list[dict],
    temperature: float = 0.3,
    max_tokens: int = 500,
    timeout_s: float = 25.0,
) -> str:
    """
    Dispatch a chat completion to the correct provider (Groq or Anthropic).

    Returns the assistant's text response.
    Falls back to Groq 70B if Anthropic fails (degraded, not broken).
    """
    if provider_name == "anthropic":
        try:
            import anthropic as anthropic_sdk

            client = anthropic_sdk.AsyncAnthropic(
                api_key=os.getenv("ANTHROPIC_API_KEY", "")
            )
            # Anthropic API uses system as a top-level param, not in messages
            system_msg = ""
            chat_messages = []
            for m in messages:
                if m["role"] == "system":
                    system_msg = m["content"]
                else:
                    chat_messages.append(m)

            resp = await asyncio.wait_for(
                client.messages.create(
                    model=model_name,
                    system=system_msg,
                    messages=chat_messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                ),
                timeout=timeout_s,
            )
            return resp.content[0].text if resp.content else ""
        except Exception as exc:
            # Fallback: degrade to Groq 70B
            logger.warning(
                "[Lexi] Anthropic failed (%s), falling back to Groq 70B", exc
            )
            provider_name = "groq"
            model_name = "llama-3.3-70b-versatile"

    # Groq path (default or fallback)
    import groq as groq_sdk

    groq_client = groq_sdk.AsyncGroq(api_key=os.getenv("GROQ_API_KEY", ""))
    resp = await asyncio.wait_for(
        groq_client.chat.completions.create(
            model=model_name,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        ),
        timeout=timeout_s,
    )
    return (resp.choices[0].message.content or "").strip()


# ---------------------------------------------------------------------------
# Context-aware ASR transcript correction via Groq LLM
# ---------------------------------------------------------------------------

CORRECTION_SYSTEM_PROMPT = (
    "You correct speech recognition errors in short voice queries "
    "to a voice assistant named Lexi in the Voxara app. Rules:\n"
    "1. Fix only obvious ASR errors — do not rephrase or add words\n"
    "2. Common fixes: 'Hot Lexi' → 'Hey Lexi', 'Lake' → 'Lexi', phonetic confusions\n"
    "3. Preserve the user's intent and sentence structure exactly\n"
    "4. If the transcript looks correct, return it unchanged\n"
    "5. Return ONLY the corrected text, nothing else"
)


async def correct_transcript(raw: str) -> str:
    """
    Use Groq Llama 3.3 70B to fix contextual ASR errors in short voice queries.

    Falls back to the raw transcript on any error (network, timeout, hallucination).
    Cost: ~$0.00002 per query. Latency: ~100-200ms.
    """
    words = raw.split()
    if len(words) < 2:
        return raw  # Single word — skip LLM

    try:
        import groq as groq_sdk

        groq_client = groq_sdk.AsyncGroq(api_key=os.getenv("GROQ_API_KEY", ""))
        resp = await asyncio.wait_for(
            groq_client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[
                    {"role": "system", "content": CORRECTION_SYSTEM_PROMPT},
                    {"role": "user", "content": raw},
                ],
                temperature=0.0,
                max_tokens=100,
            ),
            timeout=3.0,  # Hard timeout — don't block the user for correction
        )
        corrected = (resp.choices[0].message.content or "").strip()
        if not corrected:
            return raw

        # Safety guard: reject if LLM changed too much (hallucination)
        raw_lower = raw.lower()
        corrected_lower = corrected.lower()
        if raw_lower == corrected_lower:
            return raw  # No change

        # SequenceMatcher ratio — proper edit distance (not positional).
        # ratio() returns similarity 0..1; reject if <0.6 (>40% different).
        from difflib import SequenceMatcher
        similarity = SequenceMatcher(None, raw_lower, corrected_lower).ratio()
        if similarity < 0.6:
            logger.warning(
                "[Lexi] Transcript correction rejected (too different): '%s' -> '%s'",
                raw, corrected,
            )
            return raw

        logger.info(
            "[Lexi] Transcript corrected: '%s' -> '%s'", raw, corrected,
        )
        return corrected

    except Exception as exc:
        logger.warning("[Lexi] Transcript correction failed (using raw): %s", exc)
        return raw


async def translate_query_to_english(text: str) -> str:
    """
    Translate a non-English Lexi question to English for RETRIEVAL ONLY.

    Why: hybrid search is part keyword (tsvector — language-specific, zero cross-
    language match) and part semantic (multilingual embeddings — close but not
    identical across languages). So the SAME question in two languages retrieves
    different notes. Normalizing the retrieval query to English makes semantically
    equal questions retrieve the same notes regardless of the language they were
    asked in. The ANSWER still comes back in the user's language — the agent answers
    from the original question + the language instruction; only the search query is
    normalized. Fail-open: returns the original text on any error. ~100-200ms.
    """
    if not text or not text.strip():
        return text
    try:
        import groq as groq_sdk

        groq_client = groq_sdk.AsyncGroq(api_key=os.getenv("GROQ_API_KEY", ""))
        resp = await asyncio.wait_for(
            groq_client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Translate the user's short search query into English for a "
                            "notes search engine. Output ONLY the English translation and "
                            "nothing else. If it is already English, output it unchanged. "
                            "Preserve names, numbers and dates exactly."
                        ),
                    },
                    {"role": "user", "content": text},
                ],
                temperature=0.0,
                max_tokens=80,
            ),
            timeout=3.0,
        )
        out = (resp.choices[0].message.content or "").strip()
        if not out:
            return text
        logger.info("[Lexi] Retrieval query normalized to English: '%s' -> '%s'", text, out)
        return out
    except Exception as exc:
        logger.warning("[Lexi] Query translation failed (using original): %s", exc)
        return text


# ---------------------------------------------------------------------------
# DG-003 Fallback: raw transcript text search when knowledge_nodes is empty
# ---------------------------------------------------------------------------


async def _search_raw_transcripts(
    query: str, user_id: str, db, encryption_key: bytes = None,
) -> str:
    """
    Fallback text search when knowledge_nodes is empty.
    Uses Postgres ILIKE for simple keyword matching on unencrypted records.
    For encrypted records, fetches latest transcripts and decrypts with key.
    """
    select_cols = (
        "id, edited_text, raw_text, created_at, "
        "encrypted_text, encryption_iv, encryption_auth_tag, is_encrypted"
    )
    terms = [t.strip() for t in query.lower().split() if len(t.strip()) > 3]
    if not terms or encryption_key:
        # No significant terms, or encrypted mode (ILIKE can't match encrypted text)
        result = await run_sync(
            lambda: db.table("transcripts")
            .select(select_cols)
            .eq("user_id", user_id)
            .eq("is_deleted", False)
            .order("created_at", desc=True)
            .limit(3)
            .execute()
        )
    else:
        search_term = f"%{terms[0]}%"
        result = await run_sync(
            lambda: db.table("transcripts")
            .select(select_cols)
            .eq("user_id", user_id)
            .eq("is_deleted", False)
            .ilike("edited_text", search_term)
            .order("created_at", desc=True)
            .limit(3)
            .execute()
        )

    if not result.data:
        return ""

    snippets = []
    for row in result.data:
        text = ""
        if row.get("is_encrypted") and encryption_key and row.get("encrypted_text"):
            try:
                from core.encryption import decrypt_text, bytea_hex_to_bytes
                ct = bytea_hex_to_bytes(row["encrypted_text"])
                iv = bytea_hex_to_bytes(row["encryption_iv"])
                tag = bytea_hex_to_bytes(row["encryption_auth_tag"])
                text = decrypt_text(ct, iv, tag, encryption_key)[:500]
            except Exception:
                continue  # Skip records we can't decrypt
        else:
            text = (row.get("edited_text") or row.get("raw_text") or "")[:500]

        if not text:
            continue
        date = row.get("created_at", "")[:10]
        snippets.append(f"[Note from {date}]: {text}")

    return "\n\n".join(snippets)


# ---------------------------------------------------------------------------
# "Where this came from": reference the user's TRANSCRIPTS, not the extracted nodes
# ---------------------------------------------------------------------------


async def _resolve_source_transcripts(agent_sources, db, internal_uid) -> dict:
    """Map each source node id → the recording (transcript) id it should reference.

    Direct for extracted nodes (they carry source_transcript_id). For a reflect
    REPLY node (no source transcript — created by tapping "Answer" on a follow-up)
    we walk reply --expands_on--> original --> original.source_transcript_id, so the
    reply references the RECORDING it followed up on rather than surfacing as an
    orphan one-liner (founder 2026-07-06). Fails soft: any lookup error → whatever
    was resolved so far (those replies then fall back to a node reference).
    """
    eff: dict[str, str] = {}
    reply_ids: list[str] = []
    for s in agent_sources:
        nid = str(getattr(s, "id", "") or "")
        tid = getattr(s, "source_transcript_id", None)
        if tid:
            eff[nid] = str(tid)
        elif nid:
            reply_ids.append(nid)
    if not reply_ids:
        return eff
    try:
        conns = await run_sync(
            lambda: db.table("knowledge_connections")
            .select("from_node_id, to_node_id")
            .eq("user_id", str(internal_uid))
            .eq("connection_type", "expands_on")
            .eq("is_deleted", False)
            .in_("from_node_id", reply_ids)
            .execute()
        )
        reply_to_original: dict[str, str] = {}
        original_ids: list[str] = []
        for c in (conns.data or []):
            f, t = str(c["from_node_id"]), str(c["to_node_id"])
            if f not in reply_to_original:
                reply_to_original[f] = t
                original_ids.append(t)
        if original_ids:
            origs = await run_sync(
                lambda: db.table("knowledge_nodes")
                .select("id, source_transcript_id")
                .eq("user_id", str(internal_uid))
                .in_("id", original_ids)
                .execute()
            )
            orig_tx = {
                str(r["id"]): (str(r["source_transcript_id"]) if r.get("source_transcript_id") else None)
                for r in (origs.data or [])
            }
            for reply_id, orig_id in reply_to_original.items():
                tx = orig_tx.get(orig_id)
                if tx:
                    eff[reply_id] = tx
    except Exception as exc:
        logger.warning("[lexi] reply→transcript resolution failed (soft): %s", exc)
    return eff


async def _build_transcript_sources(agent_sources, db, internal_uid, key_bytes, limit: int = 5):
    """Turn the knowledge-node sources Lexi used into references to their SOURCE
    TRANSCRIPTS — the actual recordings the user made and recognizes, not the
    abstracted extraction. Deduped by recording (several nodes from one recording,
    AND a reflect reply + the note it answered, all collapse to ONE reference) and
    ordered by relevance. A node with no resolvable recording keeps a node
    reference. Snippets are decrypted server-side with this query's key.
    """
    agent_sources = list(agent_sources or [])
    eff_tx = await _resolve_source_transcripts(agent_sources, db, internal_uid)

    # Unique recording ids in relevance order (via the resolved map).
    tx_order: list[str] = []
    seen_tx: set[str] = set()
    for s in agent_sources:
        tid = eff_tx.get(str(getattr(s, "id", "") or ""))
        if tid and tid not in seen_tx:
            seen_tx.add(tid)
            tx_order.append(tid)

    # Batch-fetch those transcripts (user-scoped), then decrypt a short snippet each.
    tx_meta: dict[str, dict] = {}
    if tx_order:
        try:
            resp = await run_sync(
                lambda: db.table("transcripts")
                .select("id, edited_text, raw_text, created_at, encrypted_text, "
                        "encryption_iv, encryption_auth_tag, is_encrypted")
                .in_("id", tx_order)
                .eq("user_id", str(internal_uid))
                .eq("is_deleted", False)
                .execute()
            )
            for row in (resp.data or []):
                tx_meta[str(row["id"])] = row
        except Exception as exc:
            logger.warning("[lexi] transcript source fetch failed (falling back to nodes): %s", exc)

    def _snippet(text: str) -> str:
        text = " ".join((text or "").split())
        return (text[:70] + "…") if len(text) > 70 else (text or "A note")

    def _tx_snippet(row: dict) -> str:
        try:
            if row.get("is_encrypted") and key_bytes and row.get("encrypted_text"):
                from core.encryption import decrypt_text, bytea_hex_to_bytes
                ct = bytea_hex_to_bytes(row["encrypted_text"])
                iv = bytea_hex_to_bytes(row["encryption_iv"])
                tag = bytea_hex_to_bytes(row["encryption_auth_tag"])
                return _snippet(decrypt_text(ct, iv, tag, key_bytes))
        except Exception:
            pass
        return _snippet(row.get("edited_text") or row.get("raw_text") or "")

    out: list[dict] = []
    used_tx: set[str] = set()
    used_nodes: set[str] = set()
    for s in agent_sources:
        nid = str(getattr(s, "id", "") or "")
        tid = eff_tx.get(nid)
        if tid and tid in tx_meta:
            if tid in used_tx:
                continue
            used_tx.add(tid)
            row = tx_meta[tid]
            ca = row.get("created_at")
            out.append({
                "id": tid,
                "title": _tx_snippet(row),
                "created_at": ca if isinstance(ca, str) else (ca.isoformat() if hasattr(ca, "isoformat") else None),
                "source_type": "transcript",
            })
        elif not tid:
            # A reply whose original recording couldn't be resolved (edge missing/
            # deleted) → keep a node reference so the source is still shown.
            if not nid or nid in used_nodes:
                continue
            used_nodes.add(nid)
            title = (getattr(s, "title", "") or "").strip()
            if not title or title == "[encrypted]":
                title = _snippet(getattr(s, "content", "") or "")
            ca = getattr(s, "created_at", None)
            out.append({
                "id": nid,
                "title": title,
                "created_at": ca.isoformat() if hasattr(ca, "isoformat") else (str(ca) if ca else None),
                "source_type": "knowledge_node",
            })
        # else: recording resolved but the row wasn't found (deleted) → skip it.
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------


@router.post(
    "/chat",
    response_model=LexiChatResponse,
    status_code=status.HTTP_200_OK,
    summary="Lexi voice assistant chat",
    description=(
        "Submit a transcribed voice query and receive a Lexi response. "
        "Cost: 2 credits per query (bundled STT + LLM; TTS is device-side free). "
        "Free plan users must upgrade to access Lexi. Paid plans have monthly quotas."
    ),
)
async def lexi_chat(
    request: LexiChatRequest,
    user_id: UUID = Depends(get_current_user_id),
) -> LexiChatResponse:
    """
    Lexi voice assistant endpoint.

    Raises:
        HTTPException 403: Free users blocked from Lexi
        HTTPException 402: Insufficient credits
        HTTPException 500: LLM inference failure
    """
    # 1. Resolve plan and model routing (Track 43)
    plan_id = await run_sync(_get_plan_id, user_id)
    model_route = _resolve_model_for_plan(plan_id)

    if model_route is None:
        # Free users: no Lexi access
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "lexi_upgrade_required",
                "message": "Upgrade to use Lexi",
                "upgrade_prompt": True,
            },
        )

    provider_name, model_name = model_route

    # 2. (CP2 dual-meter collapse) Lexi is gated SOLELY by the monthly quota below.
    #    The legacy per-query credit pre-check is removed so free-for-all users (who hold
    #    0 legacy credits) aren't 402'd — "Lexi questions"/month is the single meter.

    # 3. Monthly quota — ATOMIC consume (reserve a slot up front; refund on failure)
    lexi_remaining = None
    quota_consumed = False
    try:
        supabase_admin = get_supabase_admin()
        internal_row = await run_sync(
            lambda: supabase_admin.table("users")
            .select("id")
            .eq("supabase_user_id", str(user_id))
            .maybe_single()
            .execute()
        )
        internal_uid = internal_row.data["id"] if internal_row and internal_row.data else None
        if internal_uid:
            allowed, used, limit = await run_sync(_consume_lexi_quota, str(internal_uid), plan_id)
            if not allowed:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail={
                        "error": "lexi_quota_exceeded",
                        "limit": limit,
                        "used": used,
                        "upgrade_url": "/subscription",
                    },
                )
            quota_consumed = True  # slot reserved — refund below if a later step fails
            if limit is not None:
                lexi_remaining = max(0, limit - used)  # `used` already counts this query
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning(f"Lexi quota consume failed (non-blocking): {exc}")

    # Decode encryption key if provided (for decrypting knowledge nodes / transcripts)
    key_bytes = None
    if request.encryption_key:
        try:
            from core.encryption import decode_key_from_base64
            key_bytes = decode_key_from_base64(request.encryption_key)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid encryption key")

    # 4. Context-aware transcript correction (Groq LLM)
    corrected_message = await correct_transcript(request.message)

    # 4b. Cross-language retrieval consistency: translate a non-English question to
    #     English for the SEARCH step only, so the same question in any language
    #     retrieves the same notes (hybrid search's keyword half can't cross
    #     languages). The ANSWER still returns in the user's language. Fail-open.
    retrieval_query = None
    if request.language and request.language != "en":
        retrieval_query = await translate_query_to_english(corrected_message)

    # 4. LLM inference via the existing knowledge agent (lazy imports avoid
    #    circular deps at module load time -- same pattern as chat.py)
    try:
        from core.database.connection import get_supabase_client
        from api.services.knowledge_agent import get_knowledge_agent
        from api.services.search_engine import get_search_engine

        supabase_client = get_supabase_client()

        # Check if user has any knowledge nodes — if not, return a friendly fallback
        # user_id from auth is Supabase auth UUID, but knowledge_nodes.user_id
        # stores internal users.id — must resolve first
        supabase_admin = get_supabase_admin()
        internal_row = await run_sync(
            lambda: supabase_admin.table("users")
            .select("id")
            .eq("supabase_user_id", str(user_id))
            .maybe_single()
            .execute()
        )
        internal_uid = internal_row.data["id"] if internal_row and internal_row.data else None
        if not internal_uid:
            return LexiChatResponse(
                speech_text="I don't have any notes to reference yet. Try recording some voice notes first!",
                display_text="I don't have any notes to reference yet. Try recording some voice notes first!",
                credits_used=0,
            )

        node_count_result = await run_sync(
            lambda: supabase_admin.table("knowledge_nodes")
            .select("id", count="exact")
            .eq("user_id", str(internal_uid))
            .limit(1)
            .execute()
        )
        has_knowledge_nodes = bool(node_count_result.count)
        use_fallback = False

        if not has_knowledge_nodes:
            # Check if user has any transcripts at all
            tx_count = await run_sync(
                lambda: supabase_admin.table("transcripts")
                .select("id", count="exact")
                .eq("user_id", str(internal_uid))
                .eq("is_deleted", False)
                .limit(1)
                .execute()
            )
            if not tx_count.count:
                return LexiChatResponse(
                    speech_text="I don't have any notes to reference yet. Try recording some voice notes first!",
                    display_text="I don't have any notes to reference yet. Try recording some voice notes first!",
                    credits_used=0,
                )
            # User has transcripts but no knowledge_nodes yet — use fallback text search
            use_fallback = True

        # Language instruction for non-English queries
        LANGUAGE_NAMES = {
            "en": "English", "es": "Spanish", "fr": "French", "de": "German",
            "pt": "Portuguese", "it": "Italian", "nl": "Dutch", "pl": "Polish",
            "sv": "Swedish", "da": "Danish", "no": "Norwegian", "fi": "Finnish",
            "el": "Greek", "ro": "Romanian", "uk": "Ukrainian", "zh": "Chinese",
            "ja": "Japanese", "ko": "Korean", "hi": "Hindi", "ru": "Russian",
        }
        lang_instruction = ""
        if request.language and request.language != "en":
            lang_name = LANGUAGE_NAMES.get(request.language, request.language)
            lang_instruction = f"\n\nIMPORTANT: The user is speaking in {lang_name}. Respond in {lang_name}."

        # Prepend last 6 conversation turns as context for the LLM
        enriched_question = corrected_message + lang_instruction
        if request.conversation_history:
            turns = request.conversation_history[-6:]
            lines = [
                f"{'User' if t.role == 'user' else 'Lexi'}: {t.message}"
                for t in turns
            ]
            enriched_question = (
                "Conversation so far:\n"
                + "\n".join(lines)
                + f"\n\nUser: {corrected_message}"
                + lang_instruction
            )

        lexi_sources: list[dict] = []
        if use_fallback:
            # DG-003 fallback: search raw transcripts with ILIKE
            fallback_context = await _search_raw_transcripts(
                corrected_message, str(internal_uid), supabase_admin,
                encryption_key=key_bytes,
            )
            if not fallback_context:
                fallback_context = "No matching notes found."

            # Use tier-routed LLM for fallback path (no knowledge_agent needed)
            display_text = await _llm_chat(
                provider_name=provider_name,
                model_name=model_name,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are Lexi — a warm, attentive friend who answers ONLY from the user's own "
                            "notes below. Speak to them in the first person (\"you mentioned…\"), 1–2 short "
                            "sentences, one idea. NEVER mention sources, searching, or that knowledge is "
                            "'still processing'; weave attribution naturally with human time words (yesterday, "
                            "last week). If there's nothing relevant, say warmly \"I don't have anything on that "
                            "yet — want to tell me about it?\" — no hedging. End with at most one natural "
                            "follow-up, or none. Health/money/relationships: reflect their words and a caring "
                            "check-in, never advice. Your reply is read aloud, so keep it brief."
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"My notes:\n{fallback_context}\n\nQuestion: {enriched_question}",
                    },
                ],
            )
            speech_text = _truncate_to_words(display_text, 120)
        else:
            # Normal path: semantic search via knowledge_agent
            search_engine = get_search_engine()
            agent = get_knowledge_agent(supabase_client, search_engine)

            knowledge_response = await agent.answer_query(
                question=enriched_question,
                user_id=UUID(internal_uid) if internal_uid else user_id,
                validate_credits=False,  # already verified above
                encryption_key=key_bytes,
                retrieval_query=retrieval_query,  # English-normalized search query (non-English only)
            )

            display_text = knowledge_response.answer
            speech_text = _truncate_to_words(display_text, 120)

            # Surface the notes Lexi drew from ("where this came from") as references
            # to the user's actual TRANSCRIPTS (the recordings they recognize), not the
            # abstracted knowledge nodes — deduped by recording. Falls back to a node
            # reference for manual/clipboard nodes with no source transcript.
            lexi_sources = await _build_transcript_sources(
                getattr(knowledge_response, "sources", None),
                supabase_admin,
                internal_uid,
                key_bytes,
            )

    except (InsufficientCreditsError, HTTPException):
        # Reserved a quota slot but the answer never landed — give it back.
        if quota_consumed and internal_uid:
            await run_sync(_refund_lexi_usage, str(internal_uid))
        raise
    except Exception as exc:
        logger.error(f"Lexi LLM inference failed for user {user_id}: {exc}")
        if quota_consumed and internal_uid:
            await run_sync(_refund_lexi_usage, str(internal_uid))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Lexi is unavailable right now. Please try again.",
        )
    finally:
        # Zero encryption key after use (best-effort)
        if key_bytes:
            from core.encryption import secure_zero_key
            key_ba = bytearray(key_bytes)
            secure_zero_key(key_ba)
            del key_bytes, key_ba

    # Track 43 Phase 5: Emit cost event (fire-and-forget)
    from api.billing.cost_emitter import emit_cost_event
    emit_cost_event(
        user_id=str(internal_uid) if internal_uid else None,
        provider=provider_name,
        model=model_name,
        operation="llm_query",
        units=len(display_text.split()),  # rough token proxy
        unit_type="tokens",
        cost_usd=0.0003 if provider_name == "groq" else 0.001,
    )

    # 5. (CP2 dual-meter collapse) Lexi is metered SOLELY by the atomic monthly quota
    #    consumed up front in step 3 - the legacy per-query credit deduction + the
    #    credits-based credit_low push are removed (they confused free users who hold
    #    no credits). TODO(CP2): wire the QUOTA-based running-low + mailing-list opt-in
    #    nudge (both fire at ~25% of the monthly Lexi-questions quota consumed).

    response_data = LexiChatResponse(
        speech_text=speech_text,
        display_text=display_text,
        credits_used=0,  # CP2: Lexi no longer uses the legacy credit meter (quota only)
        sources=lexi_sources,
    )
    headers = {}
    if lexi_remaining is not None:
        headers["X-Lexi-Remaining"] = str(lexi_remaining)
    return JSONResponse(content=response_data.model_dump(), headers=headers)


# ---------------------------------------------------------------------------
# Content Reporting (R25.10 — Google Play July 2025 AI Content Policy)
# ---------------------------------------------------------------------------


class LexiReportRequest(BaseModel):
    """Request body for POST /lexi/report."""

    session_id: str = Field(..., description="Session ID of the conversation being flagged")
    message_index: int = Field(..., ge=0, description="Zero-based index of the flagged assistant turn")
    reason: Optional[str] = Field(
        None,
        max_length=500,
        description="Optional free-text reason provided by the user",
    )


@router.post(
    "/report",
    status_code=status.HTTP_200_OK,
    summary="Flag a Lexi response for review",
    description=(
        "Stores a content-flagging report when a user long-presses a Lexi response bubble. "
        "Required by Google Play AI content policy (July 2025). "
        "Returns { status: 'received' } on success. "
        "Non-idempotent — each press creates a new report row."
    ),
)
async def report_lexi_response(
    body: LexiReportRequest,
    user_id: UUID = Depends(get_current_user_id),
) -> dict:
    """
    Flag a Lexi response for content review.

    Inserts a row into lexi_reports (created by migration 029_legal_compliance.sql).
    """
    try:
        supabase = get_supabase_admin()
        await run_sync(
            lambda: supabase.table("lexi_reports").insert(
                {
                    "user_id": str(user_id),
                    "session_id": body.session_id,
                    "message_index": body.message_index,
                    "reason": body.reason,
                }
            ).execute()
        )
        logger.info(
            f"[lexi/report] Stored content report from user {user_id} "
            f"session={body.session_id} idx={body.message_index}"
        )
    except Exception as exc:
        # Non-fatal — log and return success so the user is never blocked
        logger.error(f"[lexi/report] Failed to store report for user {user_id}: {exc}")

    return {"status": "received"}

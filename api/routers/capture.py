"""
Conversational Capture Router — Retention Feature (LEAN type-A MVP).

POST /capture/reflect:
  - After a user finishes a voice capture, returns ONE short, specific, varied
    clarifying question that deepens the half-formed thought in the transcript
    ALONE (no corpus, no history) — the "type A" reflection from
    docs/VOXARA_RETENTION_STRATEGY.md.
  - FREE-TIER ACCESSIBLE — this is the day-1 retention hook, NOT a paid feature.
    Unlike Lexi (which 403s free users), every tier may call this.
  - Cost kill-switch: a GENEROUS per-user daily cap (env CAPTURE_REFLECT_DAILY_CAP,
    default 30). Over the cap → 200 with reflect=null (silent no-op, never an error).
  - Robust: any Groq failure/timeout → reflect=null (never 500). A missing
    reflection must NEVER break the capture flow — the note is already saved.
  - Instrumentation: logs a `reflect_shown` usage event (reuses usage_events) so
    retention (D1/D7) can be measured later. Client logs answered/skipped separately.

ONE Groq Llama 3.3 70B call per request (~$0.0003). Type B/C (corpus connection,
open-loop) are deliberately OUT OF SCOPE for this MVP.
"""
import asyncio
import logging
import os
from datetime import datetime
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.dependencies import get_current_user_id
from api.services.embedding_service import get_embedding_service, EmbeddingService
from api.services.experiments import (
    COHORT_CONTROL,
    COHORT_TREATMENT,
    FOLLOWUP_ENGINE_EXPERIMENT,
    get_or_assign_cohort,
)
from auth.client import get_supabase_admin
from core.database.async_utils import run_sync
from core.database.connection import get_supabase_client

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/capture", tags=["capture"])

# Type-A reflection model — fixed (Groq Llama 3.3 70B) for latency + cost.
# Free-tier accessible, so we do NOT route by plan like Lexi does.
REFLECT_MODEL = "llama-3.3-70b-versatile"

# Generous daily cap per user (cost kill-switch, NOT a paywall). Over the cap
# we silently no-op with reflect=null — never surfaced as an error to the user.
DEFAULT_REFLECT_DAILY_CAP = 30

# Hard timeout — never block the capture flow waiting for a reflection.
REFLECT_TIMEOUT_S = 4.0

# Cap input so a runaway transcript can't blow up the token footprint.
MAX_TRANSCRIPT_CHARS = 4000


def _reflect_daily_cap() -> int:
    """Read the per-user daily reflect cap from env (default 30)."""
    try:
        return int(os.getenv("CAPTURE_REFLECT_DAILY_CAP", str(DEFAULT_REFLECT_DAILY_CAP)))
    except (TypeError, ValueError):
        return DEFAULT_REFLECT_DAILY_CAP


# Follow-up engine flag (SLICE 3). When false (the DEFAULT) the legacy one-shot
# reflect path runs UNCHANGED — fully reversible, byte-for-byte. When true, the
# turn is routed through the context-graph ThreadService (record_message →
# attach_or_create → decide_follow_up) so the follow-up loop grows across days
# and surfaces. The engine path FAILS OPEN exactly like the legacy path: any
# engine/LLM/DB error degrades to {reflect: null} and never 500s the capture.
def _followup_engine_enabled() -> bool:
    """Read the FOLLOWUP_ENGINE_ENABLED env flag (default false)."""
    return os.getenv("FOLLOWUP_ENGINE_ENABLED", "false").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


# ---------------------------------------------------------------------------
# Request / Response Models
# ---------------------------------------------------------------------------


class ReflectRequest(BaseModel):
    """Request body for POST /capture/reflect."""

    transcript: str = Field(
        ...,
        min_length=1,
        max_length=MAX_TRANSCRIPT_CHARS,
        description="The just-finalized capture transcript (type-A reflects on this alone)",
    )
    node_id: Optional[str] = Field(
        None,
        description="Optional knowledge node / capture id the reflection is attached to (logged for analytics)",
    )
    # --- Follow-up engine (SLICE 3) — only used when FOLLOWUP_ENGINE_ENABLED=true ---
    thread_id: Optional[str] = Field(
        None,
        description=(
            "Follow-up engine ONLY: when the user replies to a prior follow-up, the "
            "client echoes back the context_nodes.id the server returned. Present → the "
            "turn is recorded on that thread and attach/decide re-runs (resume across "
            "surfaces). Ignored when FOLLOWUP_ENGINE_ENABLED is false."
        ),
    )
    recent_context: Optional[str] = Field(
        None,
        max_length=MAX_TRANSCRIPT_CHARS,
        description=(
            "Follow-up engine ONLY: optional prior conversation snippet (e.g. the "
            "follow-up question the user is answering) for classifier disambiguation."
        ),
    )


class ReflectResponse(BaseModel):
    """Response from POST /capture/reflect."""

    reflect: Optional[str] = Field(
        None,
        description="ONE short (<40 words) clarifying question, or null (over-cap / LLM failure / empty)",
    )
    reflect_type: str = Field(
        "A",
        description="Reflection type — always 'A' (clarifying question) in this MVP",
    )
    # --- Follow-up engine (SLICE 3) — null on the legacy path ---
    thread_id: Optional[str] = Field(
        None,
        description=(
            "Follow-up engine ONLY: the context-graph thread id this turn attached to. "
            "The client MUST echo it back on the user's reply (thread_id round-trip). "
            "Always null on the legacy one-shot path (flag off)."
        ),
    )
    intent: Optional[str] = Field(
        None,
        description=(
            "Follow-up engine ONLY: the classified intent (one of "
            "open_situation/decision_pending/heavy_emotional/resolved/fleeting/factual). "
            "Always null on the legacy one-shot path (flag off)."
        ),
    )
    opt_out_offerable: bool = Field(
        False,
        description=(
            "Follow-up engine ONLY: when true the frontend MAY show the one-tap "
            "'stop asking about this' chip. True only after the topic has RECURRED "
            "(thread spans >1 message), never on first mention. Always false on the "
            "legacy one-shot path (flag off)."
        ),
    )


# ---------------------------------------------------------------------------
# Prompt — pushes for VARIETY + SPECIFICITY (avoids the Rosebud 'formulaic' failure)
# ---------------------------------------------------------------------------

REFLECT_SYSTEM_PROMPT = (
    "You are Lexi, a thinking partner inside the Voxara voice-notes app. "
    "The user just spoke a note aloud. Reply with EXACTLY ONE short follow-up "
    "question that helps them deepen or sharpen the thought they just captured.\n"
    "Hard rules:\n"
    "1. Output ONLY the question — no preamble, no 'Got it', no quotes, no markdown.\n"
    "2. Under 40 words. One sentence. End with a question mark.\n"
    "3. Be SPECIFIC to the actual content of their note — reference a concrete "
    "detail, name, decision, or tension they mentioned. Never a generic prompt "
    "like 'Tell me more' or 'How does that make you feel?'.\n"
    "4. VARY your angle: surface a hidden assumption, ask for the next concrete "
    "step or deadline, probe whether it's a decision vs an idea, ask what would "
    "make it true/false, or name a missing detail. Pick the angle that best fits "
    "THIS note.\n"
    "5. Use ONLY what is in the note. Do not invent facts, history, or past notes.\n"
    "6. Warm and curious, never clingy, never a persona — a sharp question, not a chat."
)


# ---------------------------------------------------------------------------
# Helpers (named functions so tests can patch them)
# ---------------------------------------------------------------------------


def _resolve_internal_uid(user_id: UUID) -> Optional[str]:
    """
    Resolve the Supabase auth UUID to the internal users.id.

    Mirrors the resolution used throughout lexi.py. Returns None on any error
    (caller treats a missing id as 'skip metering' rather than failing the request).
    """
    try:
        admin = get_supabase_admin()
        row = (
            admin.table("users")
            .select("id")
            .eq("supabase_user_id", str(user_id))
            .maybe_single()
            .execute()
        )
        return row.data["id"] if row and row.data else None
    except Exception as exc:
        logger.warning("[capture] internal uid resolve failed: %s", exc)
        return None


def _reflect_count_today(internal_uid: str) -> int:
    """
    Count today's reflect_shown events for this user (daily-cap check).

    Mirrors the lexi daily-cap pattern: count usage_events since UTC midnight.
    Returns 0 on any error (fail-open — never block capture on a count failure).
    """
    from datetime import datetime, timezone

    try:
        today_start = (
            datetime.now(timezone.utc)
            .replace(hour=0, minute=0, second=0, microsecond=0)
            .isoformat()
        )
        admin = get_supabase_admin()
        resp = (
            admin.table("usage_events")
            .select("event_id", count="exact")
            .eq("user_id", internal_uid)
            .eq("event_type", "reflect_shown")
            .gte("created_at", today_start)
            .execute()
        )
        return resp.count if resp and resp.count is not None else 0
    except Exception as exc:
        logger.warning("[capture] reflect daily-count failed (fail-open): %s", exc)
        return 0


def _log_reflect_shown(
    internal_uid: str,
    reflect_type: str,
    node_id: Optional[str],
    cohort: Optional[str] = None,
) -> None:
    """
    Insert a `reflect_shown` usage event (credits_deducted=0).

    Tagged with the A/B cohort (+ experiment_key) so D1/D7 retention can be split
    by arm — reflect_shown is the CONTROL arm's surface event. Non-fatal —
    instrumentation must never break the capture flow.
    """
    try:
        admin = get_supabase_admin()
        admin.table("usage_events").insert(
            {
                "user_id": internal_uid,
                "event_type": "reflect_shown",
                "credits_deducted": 0,
                "metadata": {
                    "reflect_type": reflect_type,
                    "node_id": node_id,
                    "cohort": cohort,
                    "experiment_key": FOLLOWUP_ENGINE_EXPERIMENT,
                },
            }
        ).execute()
    except Exception as exc:
        logger.warning("[capture] reflect_shown log failed (non-fatal): %s", exc)


def _log_followup_shown(
    internal_uid: str,
    thread_id: Optional[str],
    intent: Optional[str],
    cohort: Optional[str] = None,
) -> None:
    """
    Insert a `followup_shown` usage event (credits_deducted=0) for the ENGINE path.

    Separate from the legacy `reflect_shown` event so the two surfaces are
    distinguishable in analytics. Tagged with the A/B cohort (+ experiment_key) so
    D1/D7 retention can be split by arm — followup_shown is the TREATMENT arm's
    surface event. metadata = {thread_id, intent, cohort, experiment_key}. The
    frontend logs the answered/skipped events (see the Slice 3 contract). Non-fatal
    — instrumentation must never break the capture flow.
    """
    try:
        admin = get_supabase_admin()
        admin.table("usage_events").insert(
            {
                "user_id": internal_uid,
                "event_type": "followup_shown",
                "credits_deducted": 0,
                "metadata": {
                    "thread_id": thread_id,
                    "intent": intent,
                    "cohort": cohort,
                    "experiment_key": FOLLOWUP_ENGINE_EXPERIMENT,
                },
            }
        ).execute()
    except Exception as exc:
        logger.warning("[capture] followup_shown log failed (non-fatal): %s", exc)


async def _generate_reflect(transcript: str) -> Optional[str]:
    """
    ONE Groq Llama 3.3 70B call → one short clarifying question (type A).

    Returns None on any failure (network, timeout, empty) — the caller turns that
    into reflect=null. Cost ~$0.0003, hard timeout REFLECT_TIMEOUT_S.
    """
    try:
        import groq as groq_sdk

        client = groq_sdk.AsyncGroq(api_key=os.getenv("GROQ_API_KEY", ""))
        resp = await asyncio.wait_for(
            client.chat.completions.create(
                model=REFLECT_MODEL,
                messages=[
                    {"role": "system", "content": REFLECT_SYSTEM_PROMPT},
                    {"role": "user", "content": transcript[:MAX_TRANSCRIPT_CHARS]},
                ],
                # Higher temperature → more variety across captures (the dopamine driver).
                temperature=0.8,
                max_tokens=80,
            ),
            timeout=REFLECT_TIMEOUT_S,
        )
        text = (resp.choices[0].message.content or "").strip()
        if not text:
            return None
        # Strip wrapping quotes the model sometimes adds; trim to a tidy single line.
        text = text.strip().strip('"').strip("'").strip()
        text = text.splitlines()[0].strip() if text else ""
        return text or None
    except Exception as exc:
        logger.warning("[capture] reflect generation failed (returning null): %s", exc)
        return None


# ---------------------------------------------------------------------------
# Engine wording layer — turn a raw open-gap into ONE natural question.
# ---------------------------------------------------------------------------
# decide_follow_up() returns the open gap as a bare SIGNAL ("equity split with
# cofounder"), not a user-facing question. Without this step the app showed that
# fragment verbatim. This is the spec §F "design layer re-skins the wording" step:
# it converts the gap into one warm, intent-appropriate question. Tone is set by
# intent — heavy_emotional is a gentle presence check-in that must NEVER probe,
# advise, diagnose, or instruct.
_FOLLOWUP_TONE = {
    "open_situation": (
        "This is an open, unresolved situation. Ask ONE warm, specific, non-pushy "
        "question that helps them think about the open gap. Curious, never interrogating."
    ),
    "decision_pending": (
        "They have a decision they have not made yet. Offer ONE open, non-pushy "
        "invitation to think it through — never pressure them toward any answer."
    ),
    "heavy_emotional": (
        "This is emotionally heavy. Offer ONE gentle, presence-oriented check-in ONLY "
        "(in the spirit of 'how are you holding up?'). NEVER probe, advise, diagnose, "
        "instruct, or ask them to explain themselves — presence, not problem-solving."
    ),
}

_FOLLOWUP_PHRASE_SYSTEM = (
    "You write ONE short follow-up question for a private voice-notes app, spoken "
    "warmly, like a thoughtful friend who was listening. Output ONLY the question — "
    "no preamble, no quotes, no lead-in, a single sentence under 25 words. Never give "
    "advice, never stack multiple questions."
)


async def _phrase_followup_question(gap: str, intent: str, transcript: str) -> str:
    """Turn the engine's raw open-gap into ONE natural follow-up question.

    FAILS SOFT: on any Groq / timeout / empty error, returns the raw gap unchanged
    so an earned follow-up is never dropped and never worse than pre-phrasing.
    Cost ~$0.0003, hard timeout REFLECT_TIMEOUT_S. Only runs on the (minority of)
    turns that actually earn a follow-up, so the extra call is cheap in aggregate.
    """
    gap = (gap or "").strip()
    if not gap:
        return gap
    tone = _FOLLOWUP_TONE.get(intent, _FOLLOWUP_TONE["open_situation"])
    try:
        import groq as groq_sdk

        client = groq_sdk.AsyncGroq(api_key=os.getenv("GROQ_API_KEY", ""))
        user_msg = (
            f"{tone}\n\n"
            f"What they said: {transcript[:MAX_TRANSCRIPT_CHARS]}\n"
            f"The open gap to gently ask about: {gap}\n\n"
            "Write the one follow-up question now."
        )
        resp = await asyncio.wait_for(
            client.chat.completions.create(
                model=REFLECT_MODEL,
                messages=[
                    {"role": "system", "content": _FOLLOWUP_PHRASE_SYSTEM},
                    {"role": "user", "content": user_msg},
                ],
                temperature=0.7,
                max_tokens=60,
            ),
            timeout=REFLECT_TIMEOUT_S,
        )
        text = (resp.choices[0].message.content or "").strip()
        text = text.strip().strip('"').strip("'").strip()
        text = text.splitlines()[0].strip() if text else ""
        return text or gap
    except Exception as exc:
        logger.warning("[capture] follow-up phrasing failed (using raw gap): %s", exc)
        return gap


# Generic fallback when a thread is worth engaging but there's no specific gap or
# prior material to anchor on (keeps the diary conversation open without inventing).
_GENERIC_FOLLOWUP = "Anything else you'd like to add about this?"

# Cross-transcript bridge: connect today's turn to RELATED PAST turns on the same
# thread — the conversational-diary core ("you said you'd eat pudding yesterday —
# did ya?"). The model is told to REMEMBER, not advise.
_BRIDGE_SYSTEM = (
    "You are Lexi, a warm conversational diary. Over days a person records short "
    "voice notes. You are given what they shared BEFORE and what they just said "
    "TODAY. Ask ONE short, natural follow-up that CONNECTS the two — like a friend "
    "who remembers ('you said you'd X — did you?', 'last week you were worried about "
    "Y — how's that now?'). If today clearly wraps up the earlier thread, warmly "
    "confirm or celebrate it AS a question. Output ONLY the question: one sentence, "
    "under 25 words, warm and specific. Never give advice, never stack questions."
)


async def _generate_bridge_followup(today_text: str, prior_texts: List[str]) -> Optional[str]:
    """ONE follow-up that connects today's turn to related PAST turns on the thread.

    Returns None when there's no prior material or on any Groq/timeout/parse error —
    the caller then falls back to the within-turn gap or a generic follow-up. Cost
    ~$0.0004, hard timeout REFLECT_TIMEOUT_S. Only runs on turns that both earned a
    follow-up AND attached to an existing thread, so it's cheap in aggregate.
    """
    prior = [t.strip() for t in (prior_texts or []) if t and t.strip()]
    if not prior or not (today_text or "").strip():
        return None
    try:
        import groq as groq_sdk

        client = groq_sdk.AsyncGroq(api_key=os.getenv("GROQ_API_KEY", ""))
        prior_block = "\n".join(f"- {t[:400]}" for t in prior[:3])
        user_msg = (
            f"Earlier the person said:\n{prior_block}\n\n"
            f"Today the person said:\n{today_text[:MAX_TRANSCRIPT_CHARS]}\n\n"
            "Write the one connecting follow-up question now."
        )
        resp = await asyncio.wait_for(
            client.chat.completions.create(
                model=REFLECT_MODEL,
                messages=[
                    {"role": "system", "content": _BRIDGE_SYSTEM},
                    {"role": "user", "content": user_msg},
                ],
                temperature=0.7,
                max_tokens=60,
            ),
            timeout=REFLECT_TIMEOUT_S,
        )
        text = (resp.choices[0].message.content or "").strip()
        text = text.strip().strip('"').strip("'").strip()
        text = text.splitlines()[0].strip() if text else ""
        return text or None
    except Exception as exc:
        logger.warning("[capture] bridge follow-up failed (falling back): %s", exc)
        return None


# ---------------------------------------------------------------------------
# Follow-up engine path (SLICE 3) — flag-gated, additive, FAILS OPEN
# ---------------------------------------------------------------------------


async def _reflect_via_engine(
    user_id: UUID,
    internal_uid: Optional[str],
    request: "ReflectRequest",
    cohort: Optional[str] = None,
) -> ReflectResponse:
    """
    Route one capture/reply turn through the context-graph ThreadService.

    Flow:
      record_message(user_id, role='user', text, source) →
        if request.thread_id and that thread is OPEN → attach the message to it,
        else attach_or_create(...) (entity/similarity match or a fresh thread),
        and if the matched thread is opted_out/complete → resume_or_merge(...);
      decide_follow_up(node, classification) → (ask, gap).

    Returns {reflect, thread_id, intent, reflect_type}. The user-facing wording
    is the design agent's layer — we hand back the raw gap as the signal.

    FAILS OPEN: any engine/LLM/DB error → {reflect: null} (never 500). The note
    is already saved; a missing follow-up must never break the capture flow.
    """
    try:
        from api.services.followup_engine import (
            classify_turn,
            get_thread_service,
            STATUS_OPEN,
            STATUS_OPTED_OUT,
            STATUS_COMPLETE,
            INTENT_HEAVY_EMOTIONAL,
        )

        text = request.transcript
        classification = await classify_turn(text, recent_context=request.recent_context)
        svc = get_thread_service()

        # The message is the provenance anchor — recorded FIRST (before any node).
        # NOTE: request.node_id is the TRANSCRIPT id (voice capture), NOT a
        # knowledge_nodes id — and knowledge_nodes are extracted ASYNC after save,
        # so no node exists at reflect time anyway. Passing it here violated
        # context_messages.knowledge_node_id_fkey (23503) and failed the whole
        # engine open to {reflect: null} (no follow-up). Record note-less: the
        # transcript is encrypted into text_enc. (Linking the turn to the eventual
        # extracted node is a future backfill — see record_message S2 note.)
        message_id = await svc.record_message(
            user_id, role="user", text=text, source="voice",
            knowledge_node_id=None,
        )

        node: Optional[dict] = None

        # Reply on an explicit thread: record onto that thread when it is still open;
        # if the thread the client named is opted_out/complete, treat as a resume.
        if request.thread_id:
            existing = await svc._find_node_by_id(user_id, request.thread_id)
            if existing is not None:
                exstatus = existing.get("status")
                if exstatus == STATUS_OPEN:
                    node = await svc._append_provenance(existing, message_id)
                elif exstatus in (STATUS_OPTED_OUT, STATUS_COMPLETE):
                    node = await svc.resume_or_merge(user_id, classification, message_id)
            # else: stale/unknown thread_id → fall through to normal attach below.

        if node is None:
            node = await svc.attach_or_create(user_id, classification, message_id)
            # A normal turn that matches a closed (opted_out/complete) thread → resume.
            if node.get("status") in (STATUS_OPTED_OUT, STATUS_COMPLETE):
                node = await svc.resume_or_merge(user_id, classification, message_id)

        thread_id = str(node.get("id")) if node else None
        intent = classification.intent
        # Opt-out chip is offerable only after the topic recurs (provenance >1) —
        # derived from the existing column; never on a first-mention thread.
        opt_out_offerable = svc.opt_out_offerable(node) if node else False

        should_ask, gap = svc.decide_follow_up(node, classification)

        # Exhausted-thread GENERIC tail (founder 2026-07-05: "one generic is enough").
        # When a NON-emotional thread has JUST hit its follow-up cap (turns == cap —
        # its related context is spent), offer ONE plain "anything else?" then go
        # silent forever (turns > cap). Never loops. heavy_emotional is exempt (a
        # capped emotional thread stops kindly, no nudge).
        exhausted_generic = False
        if (
            not should_ask
            and (node or {}).get("status") == STATUS_OPEN
            and classification.intent != INTENT_HEAVY_EMOTIONAL
        ):
            turns = len((node or {}).get("provenance") or []) - 1
            try:
                exhausted_generic = turns == svc._cap_for(classification.intent)
            except Exception:
                exhausted_generic = False

        if not should_ask and not exhausted_generic:
            # A standalone resolved/fleeting/factual note with no prior relation, or a
            # capped thread already past its one-generic tail. (gap MAY be "" when
            # should_ask is True — the cross-transcript relation is the material below.)
            return ReflectResponse(
                reflect=None,
                reflect_type="A",
                thread_id=thread_id,
                intent=intent,
                opt_out_offerable=opt_out_offerable,
            )

        # Daily-cap kill-switch also governs the engine path (reuse reflect_shown count).
        if internal_uid:
            try:
                used_today = await run_sync(_reflect_count_today, internal_uid)
                if used_today >= _reflect_daily_cap():
                    logger.info(
                        "[capture] user %s over reflect daily cap (%d) — engine no-op",
                        internal_uid, _reflect_daily_cap(),
                    )
                    return ReflectResponse(
                        reflect=None,
                        reflect_type="A",
                        thread_id=thread_id,
                        intent=intent,
                        opt_out_offerable=opt_out_offerable,
                    )
            except Exception as exc:
                logger.warning("[capture] engine cap check failed (fail-open): %s", exc)

        # Build the follow-up. An EXHAUSTED thread gets ONE plain generic (its related
        # context is spent — no bridge). Otherwise: PRIMARY a cross-transcript BRIDGE
        # connecting today to related PAST turns ("you said you'd eat pudding yesterday
        # — did ya?"), then the within-turn gap re-skinned (spec §F), then a gentle
        # generic. Every step fails SOFT — an earned follow-up is never dropped.
        question: Optional[str]
        if exhausted_generic:
            question = _GENERIC_FOLLOWUP
        else:
            prior_texts = await svc.get_prior_context(node, exclude_message_id=message_id, limit=3)
            question = None
            if prior_texts:
                question = await _generate_bridge_followup(text, prior_texts)
            if not question and gap:
                question = await _phrase_followup_question(gap, intent, text)
            if not question:
                question = _GENERIC_FOLLOWUP

        # Instrument the engine surface (non-fatal). Frontend logs answered/skipped.
        if internal_uid:
            await run_sync(_log_followup_shown, internal_uid, thread_id, intent, cohort)

        return ReflectResponse(
            reflect=question,
            reflect_type="A",
            thread_id=thread_id,
            intent=intent,
            opt_out_offerable=opt_out_offerable,
        )
    except Exception as exc:
        # FAIL OPEN — exactly like the legacy path. Never 500 the capture.
        logger.warning("[capture] follow-up engine path failed (fail-open): %s", exc)
        return ReflectResponse(reflect=None, reflect_type="A")


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------


@router.post(
    "/reflect",
    response_model=ReflectResponse,
    status_code=status.HTTP_200_OK,
    summary="Conversational-capture reflection (type A)",
    description=(
        "Return ONE short, specific clarifying question about the just-captured "
        "transcript. FREE-TIER ACCESSIBLE (retention hook, not a paid feature). "
        "Metered by a generous per-user daily cap; over the cap returns "
        "{reflect: null}. Any LLM failure also returns {reflect: null} — never 500."
    ),
)
async def reflect(
    request: ReflectRequest,
    user_id: UUID = Depends(get_current_user_id),
) -> ReflectResponse:
    """
    Conversational-capture type-A reflection.

    Never raises 5xx for an LLM/cap/DB problem — a missing reflection silently
    degrades to reflect=null so the capture flow is never blocked.
    """
    # 1. Resolve internal user id (for metering + instrumentation).
    internal_uid = await run_sync(_resolve_internal_uid, user_id)

    # 1a. A/B cohort (STEP 3b) — deterministic + stable 50/50 split for the
    #     followup_engine_v0 experiment. Assigned once per user, never flips.
    #     FAIL-OPEN: any error returns 'control', so a cohort failure can only
    #     ever degrade to the shipped (legacy) path — never break capture.
    cohort = COHORT_CONTROL
    try:
        cohort = await get_or_assign_cohort(internal_uid, FOLLOWUP_ENGINE_EXPERIMENT)
    except Exception as exc:
        logger.warning("[capture] cohort assignment failed (fail-open → control): %s", exc)

    # 1b. SLICE 3 + A/B gate — the engine path runs ONLY when FOLLOWUP_ENGINE_ENABLED
    #     is true AND this user is in the 'treatment' arm. The CONTROL arm (and every
    #     user when the flag is off) runs the LEGACY one-shot path below, UNCHANGED —
    #     so control is the status-quo holdout that isolates the engine's incremental
    #     lift. FAILS OPEN exactly like the legacy path; the engine branch is additive.
    if _followup_engine_enabled() and cohort == COHORT_TREATMENT:
        return await _reflect_via_engine(user_id, internal_uid, request, cohort)

    # 2. Daily-cap kill-switch (generous; cost guard, NOT a paywall).
    #    If we can't resolve the user, skip metering rather than fail the request.
    if internal_uid:
        try:
            used_today = await run_sync(_reflect_count_today, internal_uid)
            if used_today >= _reflect_daily_cap():
                logger.info(
                    "[capture] user %s over reflect daily cap (%d) — silent no-op",
                    internal_uid, _reflect_daily_cap(),
                )
                return ReflectResponse(reflect=None, reflect_type="A")
        except Exception as exc:
            # Fail-open: a cap-check error must not block the reflection.
            logger.warning("[capture] cap check failed (fail-open): %s", exc)

    # 3. ONE Groq call → one clarifying question (or None on any failure).
    reflect_text = await _generate_reflect(request.transcript)

    if reflect_text is None:
        # LLM failure / empty — never a 500, just a null reflection.
        return ReflectResponse(reflect=None, reflect_type="A")

    # 4. Instrument: log reflect_shown (non-fatal). Client logs answered/skipped.
    #    Tagged with the A/B cohort (control arm) so retention splits by arm.
    if internal_uid:
        await run_sync(_log_reflect_shown, internal_uid, "A", request.node_id, cohort)

    return ReflectResponse(reflect=reflect_text, reflect_type="A")


# ---------------------------------------------------------------------------
# Follow-up opt-out (SLICE 3) — "stop asking about this thread"
# ---------------------------------------------------------------------------


class FollowUpOptOutRequest(BaseModel):
    """Body for POST /capture/followup/opt-out — one thread (context_nodes.id)."""

    thread_id: str = Field(..., min_length=1, description="The context-graph thread id to stop following up on")


class FollowUpOptOutResponse(BaseModel):
    status: str = Field(..., description="The thread's resulting status ('opted_out'), or 'not_found'")
    thread_id: str


@router.post(
    "/followup/opt-out",
    response_model=FollowUpOptOutResponse,
    status_code=status.HTTP_200_OK,
    summary="Stop following up on a thread (opt-out)",
    description=(
        "Mark one context-graph thread as opted_out so the follow-up engine never "
        "asks about it again (until the user reopens it themselves). Ownership-checked "
        "(node.user_id must match the caller) and idempotent."
    ),
)
async def followup_opt_out(
    request: FollowUpOptOutRequest,
    user_id: UUID = Depends(get_current_user_id),
) -> FollowUpOptOutResponse:
    """
    Opt out of follow-ups for a single thread. Verifies ownership via the engine's
    user-scoped fetch (a node owned by another user resolves to None → 404), then
    sets status='opted_out'. Idempotent: opting out an already-opted-out thread is a
    no-op that still returns 'opted_out'.
    """
    from api.services.followup_engine import get_thread_service

    svc = get_thread_service()
    try:
        node = await svc._find_node_by_id(user_id, request.thread_id)
    except Exception as exc:
        logger.warning("[capture] opt-out node lookup failed: %s", exc)
        raise HTTPException(status_code=500, detail="Opt-out failed")

    if node is None:
        # Unknown id OR not owned by this user — never reveal which. 404 either way.
        raise HTTPException(status_code=404, detail="Thread not found")

    updated = await svc.opt_out(node)
    return FollowUpOptOutResponse(
        status=updated.get("status", "opted_out"), thread_id=request.thread_id
    )


# ---------------------------------------------------------------------------
# Reflect-Back (#1 retention feature) — answered reflection → linked thread
# ---------------------------------------------------------------------------
# When the user ANSWERS the reflect question, persist the answer as its own
# ENCRYPTED knowledge node, auto-link it to the original thought via an
# 'expands_on' edge (created_by='ai'), and return the 2-node thread. Closes the
# loop that POST /capture/reflect opens. Encryption parity with clipboard capture:
# CIPHERTEXT ONLY — no plaintext crosses the wire. No LLM call on this path.
# Spec: docs/REFLECT_BACK_SPEC.md


class ReflectNodeCiphertext(BaseModel):
    """Client-encrypted payload for one node (encrypt-at-rest parity with clipboard capture)."""

    encrypted_content: str = Field(..., description="Base64 AES-256-GCM ciphertext")
    encryption_iv: str = Field(..., description="Base64 IV/nonce")
    encryption_auth_tag: str = Field(..., description="Base64 auth tag")
    encrypted_search_terms: Optional[str] = None
    search_terms_iv: Optional[str] = None
    search_terms_auth_tag: Optional[str] = None


class ReflectAnswerRequest(BaseModel):
    """
    Body for POST /capture/reflect/answer. CIPHERTEXT ONLY — never carries plaintext
    transcript/answer text (that would be an accidental plaintext channel). Both the
    original thought and the reply are encrypted client-side before send.
    """

    original: ReflectNodeCiphertext = Field(..., description="Ciphertext of the original captured thought")
    reply: ReflectNodeCiphertext = Field(..., description="Ciphertext of the user's spoken answer")
    encryption_key: str = Field(..., description="Base64 user key (one key encrypts both nodes)")
    source_transcript_id: Optional[str] = Field(
        None, description="Transcript the original reflect fired on (for dedup + analytics)"
    )


class ReflectThreadNode(BaseModel):
    id: str
    node_type: str


class ReflectAnswerResponse(BaseModel):
    original_node_id: Optional[str] = Field(None, description="null if the node cap skipped the original")
    reply_node_id: str
    connection_id: Optional[str] = Field(None, description="null if the link was skipped/failed (best-effort)")
    thread: List[ReflectThreadNode]


def _log_usage_event(internal_uid: str, event_type: str, metadata: dict) -> None:
    """Insert a usage_events row (credits_deducted=0). Non-fatal — never breaks the flow."""
    try:
        admin = get_supabase_admin()
        admin.table("usage_events").insert(
            {
                "user_id": internal_uid,
                "event_type": event_type,
                "credits_deducted": 0,
                "metadata": metadata,
            }
        ).execute()
    except Exception as exc:
        logger.warning("[capture] usage_event %s log failed (non-fatal): %s", event_type, exc)


def _log_first_run_activation(internal_uid: str, source_transcript_id, reply_node_id: str) -> None:
    """First-run activation — fires ONCE per user at LOOP COMPLETION (the reply node persisted),
    NOT at reflect-shown, so the activation metric only counts users who actually closed the loop
    on their own first note. Non-fatal."""
    try:
        admin = get_supabase_admin()
        existing = (
            admin.table("usage_events")
            .select("event_id")
            .eq("user_id", internal_uid)
            .eq("event_type", "first_run_activated")
            .limit(1)
            .execute()
        )
        if existing.data:
            return  # already activated — emit exactly once
        admin.table("usage_events").insert(
            {
                "user_id": internal_uid,
                "event_type": "first_run_activated",
                "credits_deducted": 0,
                "metadata": {
                    "source_transcript_id": source_transcript_id,
                    "reply_node_id": reply_node_id,
                    "reflect_type": "A",
                },
            }
        ).execute()
    except Exception as exc:
        logger.warning("[capture] first_run_activated log failed (non-fatal): %s", exc)


def _node_shim(block: ReflectNodeCiphertext, key: str):
    """Build a QuickNodeCreate-shaped object so _build_secure_node_fields can encrypt-at-rest.

    _build_secure_node_fields reads `encryption_key` per object, so each node carries the
    shared key. content='[encrypted]' is a placeholder to satisfy the required field — the
    real content lives in encrypted_content.
    """
    from api.routers.knowledge import QuickNodeCreate

    return QuickNodeCreate(
        content="[encrypted]",
        encrypted_content=block.encrypted_content,
        encryption_iv=block.encryption_iv,
        encryption_auth_tag=block.encryption_auth_tag,
        encryption_key=key,
        encrypted_search_terms=block.encrypted_search_terms,
        search_terms_iv=block.search_terms_iv,
        search_terms_auth_tag=block.search_terms_auth_tag,
    )


def _insert_secure_node(client, internal_uid: str, secure_fields: dict, source_transcript_id: Optional[str]) -> Optional[str]:
    """Insert one knowledge node from pre-built secure fields (sync — call via run_sync). Returns node id."""
    now = datetime.utcnow().isoformat()
    node_data = {
        "user_id": internal_uid,
        "title": "[encrypted]" if secure_fields.get("is_encrypted") else "Untitled",
        "node_type": "note",
        "source_transcript_id": source_transcript_id,
        "is_deleted": False,
        "created_at": now,
        "updated_at": now,
        **secure_fields,
    }
    result = client.table("knowledge_nodes").insert(node_data).execute()
    if not result.data:
        return None
    return result.data[0]["id"]


@router.post(
    "/reflect/answer",
    response_model=ReflectAnswerResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Answer a reflect question → encrypted linked thread",
    description=(
        "Persist the user's answer to a reflect question as an encrypted knowledge "
        "node, auto-link it to the original thought via an 'expands_on' edge, and "
        "return the 2-node thread. Ciphertext only; no LLM call; free-tier."
    ),
)
async def reflect_answer(
    request: ReflectAnswerRequest,
    user_id: UUID = Depends(get_current_user_id),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
) -> ReflectAnswerResponse:
    """
    Close the conversational-capture loop. The reply node MUST succeed; the original
    node + edge are BEST-EFFORT (a link failure must never lose the user's answer).
    """
    from api.routers.knowledge import _build_secure_node_fields, _get_max_nodes_for_user

    client = get_supabase_client()
    internal_uid = await run_sync(_resolve_internal_uid, user_id)
    if not internal_uid:
        # Unlike /reflect (metering-only), here we persist content — a missing id is a hard error.
        raise HTTPException(status_code=404, detail="User not found")

    # --- Node cap (we create up to 2 nodes). D2: never make Reply punitive. ---
    create_original = True
    max_nodes = await run_sync(_get_max_nodes_for_user, client, internal_uid)
    if max_nodes is not None:
        count_result = await run_sync(
            lambda: client.table("knowledge_nodes")
            .select("id", count="exact")
            .eq("user_id", internal_uid)
            .eq("is_deleted", False)
            .execute()
        )
        current = count_result.count or 0
        if current + 1 > max_nodes:
            raise HTTPException(
                status_code=403,
                detail={"error": "node_limit_reached", "upgrade_prompt": True, "limit": max_nodes},
            )
        if current + 2 > max_nodes:
            # Room for the reply but not the original — keep the reply, skip the link.
            create_original = False

    # --- 1) Reply node (MUST succeed) ---
    reply_fields = _build_secure_node_fields(_node_shim(request.reply, request.encryption_key), embedding_service)
    reply_node_id = await run_sync(_insert_secure_node, client, internal_uid, reply_fields, None)
    if not reply_node_id:
        raise HTTPException(status_code=500, detail="Failed to save reply")

    # --- 2) Original node + edge (BEST-EFFORT — never block the saved answer) ---
    original_node_id: Optional[str] = None
    connection_id: Optional[str] = None
    if create_original:
        try:
            # D1: reuse an existing extraction node for this transcript if one exists;
            # else create the original deterministically (short notes rarely have one).
            if request.source_transcript_id:
                existing = await run_sync(
                    lambda: client.table("knowledge_nodes")
                    .select("id")
                    .eq("user_id", internal_uid)
                    .eq("source_transcript_id", request.source_transcript_id)
                    .eq("is_deleted", False)
                    .order("created_at", desc=True)
                    .limit(1)
                    .execute()
                )
                if existing.data:
                    original_node_id = existing.data[0]["id"]
            if not original_node_id:
                orig_fields = _build_secure_node_fields(
                    _node_shim(request.original, request.encryption_key), embedding_service
                )
                original_node_id = await run_sync(
                    _insert_secure_node, client, internal_uid, orig_fields, request.source_transcript_id
                )
            # Inline edge insert — do NOT call create_knowledge_connection (it raises 404/409,
            # which would break the never-block guarantee). reply EXPANDS_ON original.
            if original_node_id:
                now = datetime.utcnow().isoformat()
                conn_result = await run_sync(
                    lambda: client.table("knowledge_connections")
                    .insert(
                        {
                            "user_id": internal_uid,
                            "from_node_id": reply_node_id,
                            "to_node_id": original_node_id,
                            "connection_type": "expands_on",
                            "created_by": "ai",
                            "strength": 1.0,
                            "reasoning": "Reply to Lexi reflect question",
                            "is_deleted": False,
                            "created_at": now,
                        }
                    )
                    .execute()
                )
                if conn_result.data:
                    connection_id = conn_result.data[0]["id"]
        except Exception as exc:
            logger.warning("[capture] reflect-answer original/edge best-effort failed: %s", exc)

    # --- 3) Instrument (non-fatal). reflect_answered closes the YC answer-rate gap. ---
    await run_sync(
        _log_usage_event,
        internal_uid,
        "reflect_answered",
        {"reflect_type": "A", "source_transcript_id": request.source_transcript_id, "reply_node_id": reply_node_id},
    )
    # First-run activation: the user closed the Reflect loop on their own note (emits once).
    await run_sync(
        _log_first_run_activation,
        internal_uid,
        request.source_transcript_id,
        reply_node_id,
    )
    if connection_id:
        await run_sync(
            _log_usage_event,
            internal_uid,
            "reflect_link_created",
            {"connection_type": "expands_on", "from_node_id": reply_node_id, "to_node_id": original_node_id},
        )
    await run_sync(
        _log_usage_event,
        internal_uid,
        "thread_viewed",
        {"original_node_id": original_node_id, "reply_node_id": reply_node_id},
    )

    thread: List[ReflectThreadNode] = []
    if original_node_id:
        thread.append(ReflectThreadNode(id=original_node_id, node_type="note"))
    thread.append(ReflectThreadNode(id=reply_node_id, node_type="note"))

    return ReflectAnswerResponse(
        original_node_id=original_node_id,
        reply_node_id=reply_node_id,
        connection_id=connection_id,
        thread=thread,
    )

"""
Follow-up Engine — context-graph distill + decide service (V0, slice 2).

The first concrete slice of the context layer (the moat). Implements §4 of the
follow-up engine design (`directives/founding_context/followup_engine_design.md`)
re-based on the v9 context-graph schema (`migrations/053_context_graph.sql`).

What this module owns (the WE-own-the-context level):
  - classify_turn()  — one cheap-LLM call → {intent, open_gap, topic_label, entity}
                       + a 384-dim embedding from the EXISTING embedding service.
  - ThreadService    — record_message / attach_or_create / decide_follow_up /
                       opt_out / resume_or_merge / sweep_stale.

EXPLICIT NON-GOALS (this slice):
  - ❌ NOT wired into the capture/reflect flow (next slice).
  - ❌ NOT wired into Lexi answers (next slice).
  - ❌ No FastAPI router, no user-facing wording (the design agent owns copy/feel).
    decide_follow_up returns a clean (bool, gap/question) signal only.

Storage: Supabase + pgvector (context_messages / context_nodes / context_edges).
Provenance is enforced by construction — the message is inserted FIRST, then any
node/edge references its id (the schema CHECK rejects a node with no message).

Patterns reused (codebase conventions):
  - LLM: Groq AsyncGroq (cheap llama model), same path reflect/extraction use.
  - Embedding: get_embedding_service() (all-MiniLM-L6-v2, 384-dim — why the schema
    is VECTOR(384); we never introduce a 1536/OpenAI embedding).
  - DB: get_supabase_admin() + core.database.async_utils.run_sync (sync client in
    an async context). FKs use the INTERNAL users.id, resolved from the auth uid via
    the existing _resolve_internal_user_id helper.
"""

import asyncio
import json
import logging
import os
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, List, Optional, Tuple
from uuid import UUID

from api.billing.credit_guard import _resolve_internal_user_id
from api.services.embedding_service import get_embedding_service
from auth.client import get_supabase_admin
from core import context_crypto, temporal_resolver
from core.database.async_utils import run_sync

logger = logging.getLogger(__name__)


# ============================================================================
# INTENT TAXONOMY
# ============================================================================
# Canonical 6-intent taxonomy from the design spec `04-lexi-conversation.md` §D
# ("intent → follow-up disposition"), aligned with lexi_behaviour_spec_questionnaire.md
# §D/§F. One taxonomy, two surfaces (capture-time questioneer + Lexi query-time):
#
#   intent            | follow up?       | shape
#   ------------------+------------------+--------------------------------------------
#   open_situation    | yes              | one caring check-in on the open thread
#   resolved          | no               | warm ack, don't probe
#   fleeting          | usually no       | brief reflection, not a question
#   decision_pending  | maybe one        | open, non-pushy invite
#   heavy_emotional   | gentle, optional | presence + soft check-in; NEVER probe/advise
#   factual           | no               | confirm/capture only
#
# Only open_situation / decision_pending / heavy_emotional can EVER carry a
# follow-up. heavy_emotional is the most constrained: at most one, gentle and
# presence-oriented, never probing/advice/diagnosis/instruction (spec §F safety).

INTENT_OPEN_SITUATION = "open_situation"
INTENT_DECISION_PENDING = "decision_pending"
INTENT_HEAVY_EMOTIONAL = "heavy_emotional"
INTENT_RESOLVED = "resolved"
INTENT_FLEETING = "fleeting"
INTENT_FACTUAL = "factual"

VALID_INTENTS = frozenset(
    {
        INTENT_OPEN_SITUATION,
        INTENT_DECISION_PENDING,
        INTENT_HEAVY_EMOTIONAL,
        INTENT_RESOLVED,
        INTENT_FLEETING,
        INTENT_FACTUAL,
    }
)

# The intents that represent an unresolved thread we may gently follow up on.
# open_situation     → ask when there's a real open gap (under cap).
# decision_pending   → at most ONE open, non-pushy invite.
# heavy_emotional    → at most ONE gentle, presence-oriented check-in (never probe).
OPEN_LOOP_INTENTS = frozenset(
    {INTENT_OPEN_SITUATION, INTENT_DECISION_PENDING, INTENT_HEAVY_EMOTIONAL}
)

# Intents capped to a SINGLE follow-up per thread (gentle / non-pushy by design):
# a decision invite or an emotional check-in is offered once, never repeated turn
# after turn — only open_situation keeps the multi-turn (cap=3) caring loop.
SINGLE_FOLLOW_UP_INTENTS = frozenset(
    {INTENT_DECISION_PENDING, INTENT_HEAVY_EMOTIONAL}
)

# ============================================================================
# CONFIGURATION CONSTANTS
# ============================================================================

# Hard cap of follow-ups per thread (design F2.c — the safety net; can NEVER loop).
FOLLOW_UP_TURN_CAP = 3

# Entity-resolution: embedding cosine similarity threshold for joining an open
# thread when the entity does not match exactly (design F1).
# MEASURED (2026-07-05, in prod container, all-MiniLM-L6-v2): genuinely related
# note pairs ("going to sister's wedding" ↔ "had a blast at sister's wedding",
# "party pudding plan" ↔ "party recap") score 0.54–0.64 — the original 0.82 was
# unreachable in practice, so NO note ever attached by embedding and every note
# opened its own thread (prov_len=1 across the board → the cross-transcript
# bridge never fired). Unrelated pairs score well below 0.4. 0.50 makes related
# notes actually join threads while keeping unrelated ones apart.
SIMILARITY_THRESHOLD = 0.50

# Staleness: open threads idle longer than this auto-close to 'dormant' (design F2.d).
STALE_IDLE_DAYS = 14

# Retention (design A.3 / S4): closed threads (complete/dormant) older than this are
# hard-purged by purge_expired. Default 90 days, env-overridable (CONTEXT_RETENTION_DAYS).
def _retention_days_default() -> int:
    try:
        return int(os.getenv("CONTEXT_RETENTION_DAYS", "90"))
    except (TypeError, ValueError):
        return 90


CONTEXT_RETENTION_DAYS = _retention_days_default()

# Cheap classify model. Cheap is fine here — structured JSON, short text. 8b-instant
# is the cost-floor; falls back gracefully if it returns malformed JSON.
CLASSIFY_MODEL = "llama-3.1-8b-instant"
# 8b-instant answers in ~0.5s (measured in prod); 20s was a pathological ceiling
# that let a single Groq stall balloon a reflect toward ~30s. 6s is 12x the normal
# latency — generous headroom — and caps the reflect tail. On timeout the classifier
# safe-defaults (no follow-up on a fresh thread) rather than blocking the capture.
CLASSIFY_TIMEOUT_S = 6.0

# Node status values (mirror the schema CHECK on context_nodes.status).
STATUS_OPEN = "open"
STATUS_COMPLETE = "complete"
STATUS_OPTED_OUT = "opted_out"
STATUS_DORMANT = "dormant"

# Event modality (S3 / design B.2) — mirror the migration 057 CHECK on
# context_nodes.modality. Maps the user's tense: "I will go"→planned,
# "I'm going / in progress"→ongoing, "I went / I did"→done. NULL = unknown.
MODALITY_PLANNED = "planned"
MODALITY_ONGOING = "ongoing"
MODALITY_DONE = "done"
VALID_MODALITIES = frozenset({MODALITY_PLANNED, MODALITY_ONGOING, MODALITY_DONE})

# Default node type when the classifier yields nothing more specific. 'Topic' is a
# valid context_nodes.type and is the natural bucket for a conversational thread.
DEFAULT_NODE_TYPE = "Topic"

# Edge relation used to link a resumed thread to the old (opted_out/complete) one.
# 'derived-from' is a valid context_edges.type and captures "this new thread
# derives from / merges the old one" (design: resume → new graph merged with old).
MERGE_RELATION = "derived-from"


# ============================================================================
# DATA MODELS
# ============================================================================

@dataclass
class Classification:
    """The per-turn signal: intent + open gap + topic/entity + a 384-dim embedding.

    `embedding` is computed by the EXISTING embedding service (all-MiniLM-L6-v2,
    384-dim) — NOT by the LLM. It is used for entity resolution (thread matching).
    """

    intent: str
    open_gap: Optional[str] = None
    topic_label: Optional[str] = None
    entity: Optional[str] = None
    embedding: List[float] = field(default_factory=list)
    # S2 (minimize/reference): the source knowledge note id when this turn is
    # note-backed. When set, the message stores no transcript text (the content
    # lives client-encrypted in knowledge_nodes; recall resolves it by id). Today
    # the capture path does NOT pass this through (_reflect_via_engine has no note
    # id at reflect time) → stays None; see record_message/attach_or_create TODOs.
    knowledge_node_id: Optional[str] = None
    # S3 (temporal grounding): the LLM EXTRACTS the raw relative/temporal phrase the
    # user spoke ("tomorrow", "this morning", "last Tuesday", "June 3"); the
    # deterministic core.temporal_resolver does the date math on it, anchored to the
    # turn's created_at → valid_from/valid_to. None = no temporal claim (leave null).
    time_expression: Optional[str] = None
    # S3 (modality): planned / ongoing / done — the user's tense. "I will/going to"→
    # planned; "I'm -ing"→ongoing; past tense / "I did/went"→done. None = unknown.
    event_modality: Optional[str] = None

    @property
    def is_open_loop(self) -> bool:
        return self.intent in OPEN_LOOP_INTENTS


# A safe default used whenever classification cannot be trusted (malformed LLM
# output, empty text, etc.): treat as fleeting → never follow up. Never raises.
def _safe_default_classification(embedding: Optional[List[float]] = None) -> Classification:
    return Classification(
        intent=INTENT_FLEETING,
        open_gap=None,
        topic_label=None,
        entity=None,
        embedding=embedding or [],
    )


# ============================================================================
# LLM CLASSIFIER (cheap structured call)
# ============================================================================

_CLASSIFY_SYSTEM_PROMPT = (
    "You label a single thing a user said to a private voice-notes app, so the app "
    "can decide whether to gently follow up later. Return ONLY a JSON object — no "
    "prose, no markdown fences.\n"
    "Schema:\n"
    '  "intent": one of '
    '["open_situation","decision_pending","heavy_emotional","resolved","fleeting","factual"]\n'
    '  "open_gap": the single unresolved thread as a short phrase, or null. '
    "(e.g. \"did they see a doctor?\") Only set this for "
    "open_situation/decision_pending/heavy_emotional.\n"
    '  "topic_label": a short topic label like "health: fever" or "project: launch", or null\n'
    '  "entity": the primary entity (a person, project, or thing), or null\n'
    '  "time_expression": the RAW time phrase the user said, exactly as a short '
    'phrase ("tomorrow", "this morning", "last Tuesday", "next week", "in two days", '
    'or an explicit date like "June 3"), or null if no time was mentioned. Do NOT '
    "convert it to a date — copy the words. Only set it if a real time was said.\n"
    '  "event_modality": one of ["planned","ongoing","done"], or null. '
    'planned = the user WILL do it / is going to / is planning to (future intent); '
    'ongoing = it is happening now / in progress ("I\'m -ing"); '
    'done = it already happened (past tense, "I did", "I went"). null if unclear.\n'
    "Definitions:\n"
    "- open_situation: an ongoing situation with something still unresolved "
    "(e.g. running a fever and wanting to see a doctor).\n"
    "- decision_pending: a decision or intention the user is weighing but has not made.\n"
    "- heavy_emotional: something heavy or emotional — grief, fear, loneliness, "
    "burnout, a hard day. Here the open_gap is a GENTLE check-in on how they are "
    "(e.g. \"how are you holding up?\"), NEVER a probe for details or any advice.\n"
    "- resolved: the user is closing out a situation (\"all good now\").\n"
    "- fleeting: a passing observational remark with nothing to follow up on.\n"
    "- factual: a stable fact, preference, or logistical detail — no open loop.\n"
    "Be conservative: when unsure, prefer fleeting and open_gap null. If a turn is "
    "emotionally heavy, prefer heavy_emotional over open_situation."
)


async def _call_classify_llm(text: str, recent_context: Optional[str]) -> str:
    """Make the single cheap Groq call. Returns the raw model text (may be malformed).

    Mirrors the Groq dispatch used in api.routers.lexi / knowledge_agent. The caller
    is responsible for defensive JSON parsing + fallback — this never tries to repair.
    """
    import groq as groq_sdk  # deferred import so tests can mock without the SDK

    user_content = text
    if recent_context:
        user_content = f"Recent context:\n{recent_context}\n\nNew turn:\n{text}"

    client = groq_sdk.AsyncGroq(api_key=os.getenv("GROQ_API_KEY", ""))
    completion = await asyncio.wait_for(
        client.chat.completions.create(
            model=CLASSIFY_MODEL,
            messages=[
                {"role": "system", "content": _CLASSIFY_SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
            temperature=0.1,
            max_tokens=200,
            response_format={"type": "json_object"},
        ),
        timeout=CLASSIFY_TIMEOUT_S,
    )
    return completion.choices[0].message.content or ""


def _parse_classification_json(raw: str) -> Optional[dict]:
    """Best-effort parse of the classifier output. Returns None if unusable.

    Tolerates a leading/trailing markdown fence or stray prose around the JSON.
    """
    if not raw or not raw.strip():
        return None
    candidate = raw.strip()
    # Strip a ```json ... ``` fence if the model added one despite instructions.
    if candidate.startswith("```"):
        candidate = candidate.strip("`")
        if candidate.lower().startswith("json"):
            candidate = candidate[4:]
        candidate = candidate.strip()
    try:
        obj = json.loads(candidate)
        return obj if isinstance(obj, dict) else None
    except (json.JSONDecodeError, ValueError):
        # Last resort: grab the outermost {...} span.
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                obj = json.loads(candidate[start : end + 1])
                return obj if isinstance(obj, dict) else None
            except (json.JSONDecodeError, ValueError):
                return None
        return None


async def classify_turn(
    text: str,
    recent_context: Optional[str] = None,
) -> Classification:
    """Classify one conversational turn into a Classification.

    One cheap LLM call for intent/gap/topic/entity, plus a 384-dim embedding from
    the existing embedding service (NOT the LLM). DEFENSIVE: any malformed LLM
    output or LLM error falls back to a safe default (intent=fleeting, no follow-up)
    — this NEVER raises into the caller.

    Args:
        text: the user's turn (or a Lexi turn) to classify.
        recent_context: optional prior conversation snippet for disambiguation.

    Returns:
        Classification (always — never None, never raises).
    """
    # Embedding first — it is local/cheap and never depends on the LLM. Done in a
    # thread (model.encode is blocking) to keep the async caller responsive.
    embedding: List[float] = []
    if text and text.strip():
        try:
            embedding = await run_sync(get_embedding_service().generate_embedding, text)
        except Exception as emb_exc:  # never let embedding failure break classification
            logger.warning("classify_turn: embedding failed: %s", emb_exc)
            embedding = []

    if not text or not text.strip():
        return _safe_default_classification(embedding)

    try:
        raw = await _call_classify_llm(text, recent_context)
    except Exception as llm_exc:
        logger.warning("classify_turn: LLM call failed (%s) — safe default", llm_exc)
        return _safe_default_classification(embedding)

    parsed = _parse_classification_json(raw)
    if parsed is None:
        logger.warning("classify_turn: malformed JSON from classifier — safe default")
        return _safe_default_classification(embedding)

    intent = parsed.get("intent")
    if intent not in VALID_INTENTS:
        logger.warning("classify_turn: unknown intent %r — safe default", intent)
        return _safe_default_classification(embedding)

    def _clean(v: Any) -> Optional[str]:
        if not isinstance(v, str):
            return None
        v = v.strip()
        return v or None

    open_gap = _clean(parsed.get("open_gap"))
    # Only open loops carry a real gap — drop any gap the model attached elsewhere.
    if intent not in OPEN_LOOP_INTENTS:
        open_gap = None

    # S3 temporal: keep the raw expression as-is (resolver does the math). Modality
    # must be one of the enum values or it is dropped (malformed → None, safe).
    time_expression = _clean(parsed.get("time_expression"))
    event_modality = _clean(parsed.get("event_modality"))
    if event_modality is not None and event_modality not in VALID_MODALITIES:
        event_modality = None

    return Classification(
        intent=intent,
        open_gap=open_gap,
        topic_label=_clean(parsed.get("topic_label")),
        entity=_clean(parsed.get("entity")),
        embedding=embedding,
        time_expression=time_expression,
        event_modality=event_modality,
    )


# ============================================================================
# THREAD SERVICE (graph state: attach/match/decide/opt-out/merge/sweep)
# ============================================================================

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _to_pgvector(embedding: List[float]) -> Optional[str]:
    """Format a 384-dim float list as a pgvector literal '[a,b,c]' (or None)."""
    if not embedding:
        return None
    return "[" + ",".join(str(float(x)) for x in embedding) + "]"


def _parse_embedding(embedding: Any) -> List[float]:
    """Parse a stored embedding (list or pgvector string) back to a float list.

    Mirrors SearchEngine._parse_embedding — the codebase convention.
    """
    if isinstance(embedding, list):
        return [float(x) for x in embedding]
    if isinstance(embedding, str):
        try:
            return [float(x) for x in json.loads(embedding)]
        except (json.JSONDecodeError, ValueError):
            inner = embedding.strip().strip("[]")
            if not inner:
                return []
            try:
                return [float(x) for x in inner.split(",")]
            except ValueError:
                return []
    return []


# -- content decryption: rehydrate the plaintext view of an encrypted row -----
# The DB stores content ONLY in the *_enc columns (Fernet tokens, v0.1 — the old
# plaintext columns are deprecated/unwritten). Any path that hands a node/message
# back to a caller passes the row through these so the caller sees the same
# plaintext field names it always did (label/value/topic_label/entity/open_gap/
# text), transparently decrypted. Mutates a COPY — never the stored row.

# (col_on_row, enc_col) pairs for context_nodes content fields.
_NODE_ENC_FIELDS = (
    ("label", "label_enc"),
    ("value", "value_enc"),
    ("topic_label", "topic_label_enc"),
    ("entity", "entity_enc"),
    ("open_gap", "open_gap_enc"),
)


def _decrypt_node(node: Optional[dict]) -> Optional[dict]:
    """Return a copy of a context_nodes row with *_enc fields decrypted in place.

    Each plaintext-named key (label/value/...) is populated from its *_enc token.
    Fail-closed: a missing/invalid key raises (we never silently surface ciphertext
    or None for content that exists). None row passes through.
    """
    if node is None:
        return None
    out = dict(node)
    for plain_col, enc_col in _NODE_ENC_FIELDS:
        if enc_col in out:
            out[plain_col] = context_crypto.decrypt(out.get(enc_col))
    return out


def _decrypt_message(message: Optional[dict]) -> Optional[dict]:
    """Return a copy of a context_messages row with text_enc decrypted into `text`."""
    if message is None:
        return None
    out = dict(message)
    if "text_enc" in out:
        out["text"] = context_crypto.decrypt(out.get("text_enc"))
    return out


class ThreadService:
    """Owns context-graph thread state on top of the v0 schema.

    A "thread" = an open context_node (status='open') + its linked messages
    (provenance[]). This service records messages, attaches turns to / creates
    threads, decides follow-ups, and handles opt-out / resume / stale sweep.

    All DB access goes through the sync supabase ADMIN client wrapped in run_sync
    (sync client in an async context — the codebase convention). FKs use the
    INTERNAL users.id; pass the auth uid and it is resolved once per call.
    """

    def __init__(self, supabase_admin=None, embedding_service=None):
        self.client = supabase_admin or get_supabase_admin()
        self.embedding_service = embedding_service or get_embedding_service()

    # -- internal: auth uid → internal users.id (FKs are internal id) -------
    async def _internal_user_id(self, user_id) -> str:
        """Resolve auth uid → internal users.id string. Raises if unresolvable."""
        # Already an internal id passed through? We still resolve to be safe: the
        # helper handles both a stored auth uid and an existing row.
        internal = await run_sync(_resolve_internal_user_id, self.client, user_id)
        if internal is None:
            raise ValueError(f"Could not resolve internal user id for {user_id}")
        return str(internal)

    # -- record_message: the provenance anchor (insert FIRST) ----------------
    async def record_message(
        self,
        user_id,
        role: str,
        text: str,
        source: str = "voice",
        knowledge_node_id: Optional[str] = None,
    ) -> str:
        """Insert an append-only context_messages row; return its id.

        This is the provenance anchor — call it BEFORE creating any node/edge so
        the schema's provenance CHECK (>=1 message) is satisfiable by construction.

        v0.1 privacy (S1/S2): the transcript is NEVER stored in plaintext. It is
        encrypted into `text_enc` (Fernet) — UNLESS this turn is note-backed
        (`knowledge_node_id` given), in which case we store NO text at all (neither
        plaintext nor ciphertext): the content lives client-encrypted in
        knowledge_nodes and is recalled by id (S2 minimize/reference). The
        deprecated plaintext `text` column is never written.

        S2 note: `knowledge_node_id` must be a real knowledge_nodes id (FK). The
        voice capture path (_reflect_via_engine) canNOT supply one at reflect time —
        request.node_id is the TRANSCRIPT id, and the knowledge_node is extracted
        async after save — so it passes None and the turn is encrypted into text_enc.
        Referencing the eventual node (store-no-text) is a future backfill once
        extraction has run. Callers that DO hold a valid knowledge_nodes id may pass
        it to get the reference-only (no-text) storage.
        """
        internal_uid = await self._internal_user_id(user_id)
        row = {
            "user_id": internal_uid,
            "role": role,
            "source": source,
            # Deprecated plaintext column — explicitly NULL (now nullable in 057).
            "text": None,
        }
        if knowledge_node_id:
            # Note-backed turn: reference the encrypted note, store no text.
            row["knowledge_node_id"] = knowledge_node_id
            row["text_enc"] = None
        else:
            # Non-note turn (e.g. a Lexi turn): encrypt the text at rest.
            row["text_enc"] = context_crypto.encrypt(text)
        resp = await run_sync(
            lambda: self.client.table("context_messages").insert(row).execute()
        )
        if not resp.data:
            raise RuntimeError("record_message: insert returned no row")
        return resp.data[0]["id"]

    # -- _find_node_by_id: ownership-scoped fetch (FK is internal id) --------
    async def _find_node_by_id(self, user_id, node_id: str) -> Optional[dict]:
        """Fetch one context_node by id, SCOPED to this user (ownership by construction).

        Returns the row only if it belongs to the caller (user_id matches the node's
        internal user_id). Returns None when the id is unknown OR owned by someone
        else — so a caller can never act on another user's thread. Used by the
        capture reply path (resume on a named thread) and the opt-out endpoint.
        """
        if not node_id:
            return None
        internal_uid = await self._internal_user_id(user_id)
        resp = await run_sync(
            lambda: self.client.table("context_nodes")
            .select("*")
            .eq("id", node_id)
            .eq("user_id", internal_uid)
            .limit(1)
            .execute()
        )
        return _decrypt_node(resp.data[0]) if resp.data else None

    # -- get_prior_context: the cross-transcript BRIDGE material --------------
    async def get_prior_context(
        self,
        node: Optional[dict],
        exclude_message_id: Optional[str] = None,
        limit: int = 3,
    ) -> List[str]:
        """Return the decrypted text of a thread's PRIOR turns (most-recent first).

        This is the raw material for a cross-transcript follow-up: given the matched
        thread's provenance (message ids linked across days), fetch those
        context_messages, DROP the current turn (exclude_message_id) and any
        note-backed/text-less rows, decrypt text_enc, and return up to `limit` prior
        texts newest-first. Empty when this is a fresh thread (no prior turns).

        FAILS SOFT: any error → [] so a follow-up never breaks on retrieval.
        """
        try:
            provenance = list((node or {}).get("provenance") or [])
            prior_ids = [m for m in provenance if m and m != exclude_message_id]
            if not prior_ids:
                return []
            resp = await run_sync(
                lambda: self.client.table("context_messages")
                .select("id, text_enc, created_at")
                .in_("id", prior_ids)
                .order("created_at", desc=True)
                .limit(limit)
                .execute()
            )
            texts: List[str] = []
            for row in resp.data or []:
                if not row.get("text_enc"):
                    continue  # note-backed / text-less turn — nothing to quote
                dec = _decrypt_message(row)
                t = (dec.get("text") or "").strip() if dec else ""
                if t:
                    texts.append(t)
            return texts
        except Exception as exc:
            logger.warning("get_prior_context failed (%s) — no prior context", exc)
            return []

    # -- attach_or_create: entity / similarity match else new node -----------
    async def attach_or_create(
        self,
        user_id,
        classification: Classification,
        message_id: str,
        anchor: Optional[datetime] = None,
    ) -> dict:
        """Find an OPEN node matching this turn (entity OR embedding) else create one.

        Resolution order (design F1):
          1. exact entity match on an open node (cheap, indexed), then
          2. embedding cosine similarity >= SIMILARITY_THRESHOLD against open nodes.
        On a match: append message_id to provenance (always). On no match: CREATE a
        new open node (provenance=[message_id], embedding, topic_label, entity, type).

        `anchor` (S3) is the turn's recording timestamp used to ground the relative
        time expression into absolute valid_from/valid_to. Defaults to now (the
        message was just recorded). On a match we update the window only if the new
        turn carries a more specific time (never overwrite an absolute with null).
        """
        internal_uid = await self._internal_user_id(user_id)

        matched = await self._find_open_match(internal_uid, classification)
        if matched is not None:
            return await self._update_temporal_on_append(
                await self._append_provenance(matched, message_id),
                classification,
                anchor,
            )

        return await self._create_node(internal_uid, classification, message_id, anchor)

    async def _find_open_match(
        self, internal_uid: str, classification: Classification
    ) -> Optional[dict]:
        """Return an open node matching by entity, else by embedding similarity.

        v0.1: exact-match is on `entity_hash` (keyed HMAC of the normalized entity),
        NOT the deprecated plaintext `entity` column — so the fast exact path
        survives encryption. The returned row is decrypted before it leaves here.
        """
        # 1. Exact entity match via the keyed hash (only when we have an entity).
        ent_hash = context_crypto.entity_hash(classification.entity)
        if ent_hash:
            resp = await run_sync(
                lambda: self.client.table("context_nodes")
                .select("*")
                .eq("user_id", internal_uid)
                .eq("status", STATUS_OPEN)
                .eq("entity_hash", ent_hash)
                .limit(1)
                .execute()
            )
            if resp.data:
                return _decrypt_node(resp.data[0])

        # 2. Embedding similarity over the user's open nodes (Python-side cosine,
        #    the established search_engine convention — no pgvector RPC needed in V0).
        if classification.embedding:
            resp = await run_sync(
                lambda: self.client.table("context_nodes")
                .select("*")
                .eq("user_id", internal_uid)
                .eq("status", STATUS_OPEN)
                .not_.is_("embedding", "null")
                .limit(500)
                .execute()
            )
            best: Optional[dict] = None
            best_sim = SIMILARITY_THRESHOLD
            for node in resp.data or []:
                node_emb = _parse_embedding(node.get("embedding"))
                if not node_emb:
                    continue
                sim = self.embedding_service.calculate_similarity(
                    classification.embedding, node_emb
                )
                if sim >= best_sim:
                    best_sim = sim
                    best = node
            if best is not None:
                return _decrypt_node(best)

        return None

    async def _append_provenance(self, node: dict, message_id: str) -> dict:
        """Append message_id to a node's provenance[] (dedup) and return the node."""
        provenance = list(node.get("provenance") or [])
        if message_id not in provenance:
            provenance.append(message_id)
        resp = await run_sync(
            lambda: self.client.table("context_nodes")
            .update({"provenance": provenance})
            .eq("id", node["id"])
            .execute()
        )
        # The update returns the raw (encrypted) row → decrypt it; on the no-row
        # fallback `node` is already the decrypted match passed in by the caller.
        if resp.data:
            return _decrypt_node(resp.data[0])
        return {**node, "provenance": provenance}

    async def _create_node(
        self,
        internal_uid: str,
        classification: Classification,
        message_id: str,
        anchor: Optional[datetime] = None,
    ) -> dict:
        """Insert a new open context_node anchored to message_id.

        v0.1 privacy (S1): content fields are stored ONLY encrypted (Fernet) in the
        *_enc columns; the deprecated plaintext columns (label/value/topic_label/
        entity) are explicitly NULL. `entity_hash` (keyed HMAC of the normalized
        entity) is stored for the exact-match lookup path. `open_gap_enc` persists
        the server-derived follow-up gap so a follow-up survives across sessions.
        S2: `knowledge_node_id` references a source note when the turn is note-backed.

        S3 (temporal grounding): the raw `time_expression` is resolved to an absolute
        (valid_from, valid_to) window by the DETERMINISTIC core.temporal_resolver,
        anchored to this turn's recording time (`anchor`, default now); `modality`
        is set from `event_modality`. Dates + modality are STRUCTURAL metadata (not
        free-text content) so they are stored UNENCRYPTED (design A.1 / B.2).
        """
        row = {
            "user_id": internal_uid,
            "type": DEFAULT_NODE_TYPE,
            "provenance": [message_id],  # provenance CHECK satisfied by construction
            "status": STATUS_OPEN,
            "sources": [],
            # Deprecated plaintext content columns — explicitly NULL (never written).
            "label": None,
            "topic_label": None,
            "entity": None,
            "value": None,
            # v0.1 encrypted content (Fernet tokens). label mirrors topic_label
            # (the prior behavior set label = topic_label).
            "label_enc": context_crypto.encrypt(classification.topic_label),
            "topic_label_enc": context_crypto.encrypt(classification.topic_label),
            "entity_enc": context_crypto.encrypt(classification.entity),
            "open_gap_enc": context_crypto.encrypt(classification.open_gap),
            # Queryable keyed hash for exact-entity thread matching (no plaintext).
            "entity_hash": context_crypto.entity_hash(classification.entity),
        }
        if classification.knowledge_node_id:
            row["knowledge_node_id"] = classification.knowledge_node_id
        pgvec = _to_pgvector(classification.embedding)
        if pgvec is not None:
            row["embedding"] = pgvec

        # S3: ground the relative time expression to absolute dates + set modality.
        valid_from, valid_to = self._resolve_window(classification, anchor)
        if valid_from is not None:
            row["valid_from"] = valid_from
            row["valid_to"] = valid_to
        if classification.event_modality in VALID_MODALITIES:
            row["modality"] = classification.event_modality

        resp = await run_sync(
            lambda: self.client.table("context_nodes").insert(row).execute()
        )
        if not resp.data:
            raise RuntimeError("_create_node: insert returned no row")
        return _decrypt_node(resp.data[0])

    @staticmethod
    def _resolve_window(
        classification: Classification, anchor: Optional[datetime]
    ) -> Tuple[Optional[str], Optional[str]]:
        """Resolve the turn's time_expression to (valid_from_iso, valid_to_iso).

        Deterministic (core.temporal_resolver). Anchor defaults to now (the turn was
        just recorded). Returns (None, None) when there is no resolvable expression
        — the caller then leaves the columns null (we never guess a date).
        """
        if not classification.time_expression:
            return (None, None)
        anchor_dt = anchor or datetime.now(timezone.utc)
        try:
            window = temporal_resolver.resolve(classification.time_expression, anchor_dt)
        except Exception as exc:  # resolver must never break a capture
            logger.warning("temporal_resolver.resolve failed (%s) — no window", exc)
            return (None, None)
        if window is None:
            return (None, None)
        valid_from, valid_to = window
        return (valid_from.isoformat(), valid_to.isoformat())

    async def _update_temporal_on_append(
        self,
        node: dict,
        classification: Classification,
        anchor: Optional[datetime],
    ) -> dict:
        """When a turn re-touches a thread, refine its window/modality if more specific.

        Rule (design B.1): update valid_from/valid_to only if THIS turn carries a
        resolvable event time (never overwrite an existing absolute window with null).
        Modality is updated when this turn states one (a planned thing becoming done
        is a real signal). No-op (returns the node unchanged) when the turn carries
        neither — so a plain "still thinking about it" reply never blanks the window.
        """
        valid_from, valid_to = self._resolve_window(classification, anchor)
        patch: dict = {}
        if valid_from is not None:
            patch["valid_from"] = valid_from
            patch["valid_to"] = valid_to
        if classification.event_modality in VALID_MODALITIES:
            patch["modality"] = classification.event_modality
        if not patch:
            return node
        resp = await run_sync(
            lambda: self.client.table("context_nodes")
            .update(patch)
            .eq("id", node["id"])
            .execute()
        )
        if resp.data:
            return _decrypt_node(resp.data[0])
        return {**node, **patch}

    # -- decide_follow_up: the WE-own-the-context decision -------------------
    def decide_follow_up(
        self, node: dict, classification: Classification
    ) -> Tuple[bool, Optional[str]]:
        """Decide whether to ask ONE follow-up — and with what anchor text.

        ACTIVE BY DEFAULT (founder 2026-07-05): the engine's job is to ELICIT the
        conversational context — the graph of relations between transcripts and the
        user's intent — that Lexi and the whole diary sit on. A silent engine gathers
        nothing, so every substantive turn on an open thread engages (bridge to prior
        context when it exists, else a topic-anchored question, else one generic).
        This replaces the earlier "selective, quiet unless earned" posture, which in
        practice stayed silent on rich notes (the classifier's over-greedy 'fleeting'
        bucket) and gathered no context.

        The two guardrails that keep "active" from becoming "annoying":
          - heavy_emotional with NO gentle gap stays SILENT (presence is the answer
            surface's job; never a topic-probe — spec §D), and
          - per-thread caps still bound every thread: 3 for open_situation and the
            default, 1 for decision_pending / heavy_emotional — plus the endpoint's
            one-generic exhausted tail and the global daily cap.

        Returns (should_ask, anchor_text). anchor_text is the best available signal
        (open_gap → topic_label → entity) and MAY be "" — the caller
        (_reflect_via_engine) then builds the bridge from prior turns, or falls back
        to a generic follow-up.
        """
        if (node or {}).get("status") != STATUS_OPEN:
            return (False, None)

        if self._turns_asked(node) >= self._cap_for(classification.intent):
            return (False, None)

        # heavy_emotional with no gentle gap → stay silent (presence, never a probe).
        if classification.intent == INTENT_HEAVY_EMOTIONAL and not classification.open_gap:
            return (False, None)

        return (
            True,
            classification.open_gap
            or classification.topic_label
            or classification.entity
            or "",
        )

    @staticmethod
    def _cap_for(intent: str) -> int:
        """Per-thread follow-up cap for an intent.

        open_situation keeps the multi-turn caring loop (cap=3, the hard safety net
        so it can NEVER loop). decision_pending and heavy_emotional are offered AT
        MOST ONCE — a single non-pushy invite / a single gentle check-in — so they
        are capped to 1 (spec §D: "maybe one" / "gentle, optional").
        """
        if intent in SINGLE_FOLLOW_UP_INTENTS:
            return 1
        return FOLLOW_UP_TURN_CAP

    @staticmethod
    def _turns_asked(node: dict) -> int:
        """Best-effort per-thread follow-up count.

        The v0 schema has no dedicated turn_count column, so we proxy it by the
        number of provenance messages beyond the first (each subsequent linked
        message is a turn on this thread). Conservative — never under the real cap
        in a way that lets it loop.
        """
        provenance = (node or {}).get("provenance") or []
        return max(0, len(provenance) - 1)

    @staticmethod
    def opt_out_offerable(node: dict) -> bool:
        """Whether the frontend may show the "stop asking about this" chip.

        Spec §D: "offer the opt-out chip only after a topic RECURS, not on first
        mention." A topic has recurred once it spans more than one linked message
        (provenance length > 1) — i.e. the user has come back to it at least once.
        Derived purely from the EXISTING provenance column (no new schema). On a
        brand-new, single-message thread this is False; it flips True on the first
        return to the topic.
        """
        provenance = (node or {}).get("provenance") or []
        return len(provenance) > 1

    # -- opt_out: mark complete, stop asking --------------------------------
    async def opt_out(self, node: dict) -> dict:
        """Opt-out mid-thread → status='opted_out' (founder rule: stop asking)."""
        resp = await run_sync(
            lambda: self.client.table("context_nodes")
            .update({"status": STATUS_OPTED_OUT})
            .eq("id", node["id"])
            .execute()
        )
        if resp.data:
            return _decrypt_node(resp.data[0])
        return {**node, "status": STATUS_OPTED_OUT}

    # -- resume_or_merge: new open node linked to the closed one -------------
    async def resume_or_merge(
        self,
        user_id,
        classification: Classification,
        message_id: str,
        anchor: Optional[datetime] = None,
    ) -> dict:
        """Resume a closed thread → NEW open node merged with the old via an edge.

        If a prior opted_out/complete node matches the new turn (entity or
        embedding similarity), we DO NOT mutate history. Instead we create a fresh
        OPEN node anchored to message_id and link it to the old node with a
        context_edges row (relation 'derived-from'). If nothing matches, this is
        just a plain attach_or_create. `anchor` (S3) grounds the new node's time
        window to the turn's recording time.
        """
        internal_uid = await self._internal_user_id(user_id)

        old = await self._find_closed_match(internal_uid, classification)
        if old is None:
            # Nothing to resume — behave like a normal attach/create.
            return await self.attach_or_create(
                user_id, classification, message_id, anchor
            )

        # Create the fresh open node (message already recorded → provenance ok).
        new_node = await self._create_node(
            internal_uid, classification, message_id, anchor
        )

        # Link new → old as a merge edge. provenance references the same message,
        # so the edge's provenance CHECK (>=1 message) is satisfied.
        edge_row = {
            "user_id": internal_uid,
            "type": MERGE_RELATION,
            "from_node": new_node["id"],
            "to_node": old["id"],
            "provenance": [message_id],
        }
        await run_sync(
            lambda: self.client.table("context_edges").insert(edge_row).execute()
        )
        return new_node

    async def _find_closed_match(
        self, internal_uid: str, classification: Classification
    ) -> Optional[dict]:
        """Return an opted_out/complete node matching this turn (entity/similarity).

        v0.1: exact-match on `entity_hash` (keyed HMAC), not plaintext entity. The
        returned row is decrypted before it leaves here.
        """
        closed_statuses = [STATUS_OPTED_OUT, STATUS_COMPLETE]

        ent_hash = context_crypto.entity_hash(classification.entity)
        if ent_hash:
            resp = await run_sync(
                lambda: self.client.table("context_nodes")
                .select("*")
                .eq("user_id", internal_uid)
                .in_("status", closed_statuses)
                .eq("entity_hash", ent_hash)
                .limit(1)
                .execute()
            )
            if resp.data:
                return _decrypt_node(resp.data[0])

        if classification.embedding:
            resp = await run_sync(
                lambda: self.client.table("context_nodes")
                .select("*")
                .eq("user_id", internal_uid)
                .in_("status", closed_statuses)
                .not_.is_("embedding", "null")
                .limit(500)
                .execute()
            )
            best: Optional[dict] = None
            best_sim = SIMILARITY_THRESHOLD
            for node in resp.data or []:
                node_emb = _parse_embedding(node.get("embedding"))
                if not node_emb:
                    continue
                sim = self.embedding_service.calculate_similarity(
                    classification.embedding, node_emb
                )
                if sim >= best_sim:
                    best_sim = sim
                    best = node
            if best is not None:
                return _decrypt_node(best)

        return None

    # -- sweep_stale: idle open nodes → dormant -----------------------------
    async def sweep_stale(self, idle_days: int = STALE_IDLE_DAYS) -> int:
        """Open nodes idle > idle_days → status='dormant'. Returns the count swept.

        Idleness is measured against updated_at (the trigger keeps it fresh on every
        provenance append). Resumable later via resume_or_merge.
        """
        cutoff = (datetime.now(timezone.utc) - timedelta(days=idle_days)).isoformat()
        resp = await run_sync(
            lambda: self.client.table("context_nodes")
            .update({"status": STATUS_DORMANT})
            .eq("status", STATUS_OPEN)
            .lt("updated_at", cutoff)
            .execute()
        )
        return len(resp.data or [])

    # -- purge_expired: hard-delete old closed threads (retention, S4) -------
    async def purge_expired(self, retention_days: int = CONTEXT_RETENTION_DAYS) -> int:
        """Hard-delete closed threads older than retention_days. Returns nodes purged.

        Retention (design A.3): a closed thread (status complete/dormant) idle past
        the retention window carries only ciphertext nobody will follow up on — purge
        it. FK-SAFE delete ORDER (does not rely on CASCADE, which the in-memory test
        fake lacks): edges referencing the doomed nodes → the nodes → then messages
        that are no longer referenced by ANY surviving node's provenance.

        Configurable via the CONTEXT_RETENTION_DAYS env (default 90). Open and recent
        threads are untouched. Idleness is measured against updated_at.
        """
        cutoff = (
            datetime.now(timezone.utc) - timedelta(days=retention_days)
        ).isoformat()

        # 1. Find the closed, expired nodes (complete/dormant, idle past cutoff).
        doomed: list[dict] = []
        for status in (STATUS_COMPLETE, STATUS_DORMANT):
            resp = await run_sync(
                lambda status=status: self.client.table("context_nodes")
                .select("*")
                .eq("status", status)
                .lt("updated_at", cutoff)
                .limit(1000)
                .execute()
            )
            doomed.extend(resp.data or [])
        if not doomed:
            return 0

        doomed_ids = [n["id"] for n in doomed]

        # 2. Delete edges that reference a doomed node (from_node OR to_node).
        #    FK is ON DELETE CASCADE in the DB, but we delete explicitly first so
        #    the order is FK-safe and behavior is identical with/without cascade.
        for node_id in doomed_ids:
            await run_sync(
                lambda node_id=node_id: self.client.table("context_edges")
                .delete()
                .eq("from_node", node_id)
                .execute()
            )
            await run_sync(
                lambda node_id=node_id: self.client.table("context_edges")
                .delete()
                .eq("to_node", node_id)
                .execute()
            )

        # 3. Delete the doomed nodes themselves.
        for node_id in doomed_ids:
            await run_sync(
                lambda node_id=node_id: self.client.table("context_nodes")
                .delete()
                .eq("id", node_id)
                .execute()
            )

        # 4. Clean up orphaned messages: those referenced ONLY by now-deleted nodes.
        #    Gather every message id still referenced by a SURVIVING node, then
        #    delete the doomed nodes' provenance messages that no survivor references.
        survivors_resp = await run_sync(
            lambda: self.client.table("context_nodes")
            .select("provenance")
            .execute()
        )
        still_referenced: set = set()
        for row in survivors_resp.data or []:
            for mid in row.get("provenance") or []:
                still_referenced.add(mid)

        doomed_message_ids: set = set()
        for node in doomed:
            for mid in node.get("provenance") or []:
                doomed_message_ids.add(mid)
        orphan_ids = [mid for mid in doomed_message_ids if mid not in still_referenced]
        for mid in orphan_ids:
            await run_sync(
                lambda mid=mid: self.client.table("context_messages")
                .delete()
                .eq("id", mid)
                .execute()
            )

        return len(doomed_ids)


# ============================================================================
# SINGLETON
# ============================================================================

_thread_service_instance: Optional[ThreadService] = None


def get_thread_service() -> ThreadService:
    """Get the shared ThreadService (admin client + embedding service)."""
    global _thread_service_instance
    if _thread_service_instance is None:
        _thread_service_instance = ThreadService()
    return _thread_service_instance

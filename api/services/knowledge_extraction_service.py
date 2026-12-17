"""
Knowledge Extraction Service — Track 37

Fire-and-forget background task: transcript text → LLM extraction → knowledge_nodes + embeddings.
Called from POST /transcripts via FastAPI BackgroundTasks.

CRITICAL: This function MUST NOT raise exceptions. It is a background task —
unhandled exceptions silently crash the task without affecting the user response.
"""

import json
import logging
import os
from datetime import datetime
from typing import List, Optional
from uuid import UUID

logger = logging.getLogger(__name__)

# Valid node_type values per migration 010 CHECK constraint
VALID_NODE_TYPES = frozenset({"note", "concept", "question", "insight", "task", "idea"})

EXTRACTION_SYSTEM_PROMPT = """You are a knowledge extraction engine. Extract key knowledge from voice notes.
Return a JSON object with a "nodes" array. Each node must have:
- "content": the key information (1-3 sentences, clear and standalone)
- "node_type": one of "note", "concept", "question", "insight", "task", "idea"
- "tags": array of 1-3 topic tags (lowercase)
- "terms": array of 3-10 distinctive search terms for this node (lowercase). Include proper nouns, acronyms, numbers, identifiers, and topic-specific words. Exclude common words and filler.

Rules:
- Extract 2-8 nodes per transcript (quality over quantity)
- Each node must be self-contained and meaningful
- Do not paraphrase — preserve specific names, numbers, and dates
- Skip filler phrases and meta-commentary about the recording
- Terms should help a user find this node later via keyword search
- Return valid JSON only, no markdown"""

EXTRACTION_USER_TEMPLATE = """Extract knowledge nodes from this voice note transcript:

{transcript_text}

Return JSON object with "nodes" array only."""


async def extract_knowledge_from_transcript(
    transcript_id: UUID,
    user_id: UUID,  # INTERNAL users.id — NOT auth UUID (BUG-RCA-001)
    transcript_text: str,
    language: str = "en",
    encryption_key: bytes = None,
    weather: Optional[str] = None,
) -> None:
    """
    Background task: extract knowledge nodes from transcript text.
    Fire-and-forget — caller does NOT await this.
    Logs errors but does NOT raise — never kills the parent request.
    """
    try:
        # Guard: skip very short transcripts
        if not transcript_text or len(transcript_text.strip()) < 20:
            await _update_extraction_status(transcript_id, "skipped")
            logger.info(
                "[KnowledgeExtraction] Skipped transcript %s — too short (%d chars)",
                transcript_id, len(transcript_text or ""),
            )
            return

        # Mark as processing
        await _update_extraction_status(transcript_id, "processing")

        # LLM extraction via Groq
        nodes_data = await _extract_nodes_via_llm(transcript_text, language)
        if not nodes_data:
            await _update_extraction_status(transcript_id, "failed")
            logger.warning("[KnowledgeExtraction] LLM returned no nodes for transcript %s", transcript_id)
            return

        # Insert knowledge_nodes + generate embeddings (encrypted if key provided).
        # Enforces the plan node-limit — skipped_count > 0 means the cap was hit.
        inserted_count, skipped_count = await _insert_knowledge_nodes(
            nodes_data, transcript_id, user_id, encryption_key=encryption_key, weather=weather,
        )

        # Mark complete if anything was inserted; 'skipped' if the limit blocked all
        # nodes (not a failure); 'failed' only on a genuine 0-insert/0-skip error.
        if inserted_count > 0:
            await _update_extraction_status(transcript_id, "complete")
            logger.info(
                "[KnowledgeExtraction] Extracted %d nodes from transcript %s",
                inserted_count, transcript_id,
            )
        elif skipped_count > 0:
            await _update_extraction_status(transcript_id, "skipped")
        else:
            await _update_extraction_status(transcript_id, "failed")
            logger.warning(
                "[KnowledgeExtraction] LLM returned %d nodes but 0 inserted for transcript %s",
                len(nodes_data), transcript_id,
            )

        # Track 42: Push notification — knowledge_ready (only if nodes inserted)
        if inserted_count > 0:
            try:
                from api.services.notification_service import send_push
                # Voxara-voice copy (handoff specs/REVIEW-RESPONSE.md "note processed / ready"):
                # human, lowercase-friendly, no system words ("analyzed"/"organized"/"unlocked"/"fact").
                await send_push(
                    user_id=user_id,
                    notification_type="knowledge_ready",
                    title="your note's all set",
                    body="Lexi tidied up what you just said \u2014 come see.",
                    data={
                        "transcript_id": str(transcript_id),
                        "_subtitle": "from Lexi",
                        "_category": "knowledge_ready",
                    },
                    # Only the FIRST note of the day notifies (founder 2026-07-05) —
                    # avoids a "tidied up" ping after every single recording.
                    max_per_day=1,
                )
            except Exception as push_exc:
                logger.debug("[KnowledgeExtraction] Push notification failed (non-fatal): %s", push_exc)

        # Notify when the plan node-limit blocked some/all extracted knowledge.
        # Async background flow — a push is the right surface (no synchronous popup).
        if skipped_count > 0:
            try:
                from api.services.notification_service import send_push
                await send_push(
                    user_id=user_id,
                    notification_type="knowledge_limit_reached",
                    # Free-for-all: there is no "plan" to outgrow, and the NOTE is always saved in
                    # full — only Lexi's extracted knowledge paused. Copy must NOT imply the note was
                    # lost. Fires only near the 10k safety ceiling (max_per_day=1), i.e. ~never.
                    title="lexi's memory shelf is full",
                    body="Your notes are all saved. Lexi's holding a huge amount already — clear a few old items and it'll keep capturing more.",
                    data={
                        "_subtitle": "your notes are safe",
                        "_category": "limit_reached",
                        "transcript_id": str(transcript_id),
                    },
                    max_per_day=1,
                )
            except Exception as push_exc:
                logger.debug("[KnowledgeExtraction] limit-reached push failed (non-fatal): %s", push_exc)

    except Exception as exc:
        logger.error(
            "[KnowledgeExtraction] Failed for transcript %s: %s",
            transcript_id, exc, exc_info=True,
        )
        try:
            await _update_extraction_status(transcript_id, "failed")
        except Exception:
            pass  # Best effort — don't let status update failure mask the real error


async def _extract_nodes_via_llm(
    transcript_text: str,
    language: str,
) -> Optional[List[dict]]:
    """Call Groq to extract structured knowledge nodes from transcript text."""
    try:
        import groq as groq_sdk

        api_key = os.getenv("GROQ_API_KEY", "")
        if not api_key:
            logger.error("[KnowledgeExtraction] GROQ_API_KEY not set — cannot extract")
            return None

        client = groq_sdk.AsyncGroq(api_key=api_key)

        lang_hint = ""
        if language and language != "en":
            lang_hint = f"\n\nNote: This transcript is in language code '{language}'. Extract knowledge in the same language."

        response = await client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": EXTRACTION_USER_TEMPLATE.format(
                        transcript_text=transcript_text,
                    ) + lang_hint,
                },
            ],
            temperature=0.1,
            max_tokens=2000,
            response_format={"type": "json_object"},
        )

        raw = response.choices[0].message.content or ""
        parsed = json.loads(raw)

        # Accept both {"nodes": [...]} and bare [...]
        if isinstance(parsed, list):
            nodes = parsed
        elif isinstance(parsed, dict) and "nodes" in parsed:
            nodes = parsed["nodes"]
        else:
            logger.warning("[KnowledgeExtraction] Unexpected LLM response format: %s", type(parsed))
            return None

        # Validate each node
        valid_nodes = []
        for node in nodes:
            if not isinstance(node, dict):
                continue
            content = node.get("content", "").strip()
            if not content:
                continue
            node_type = node.get("node_type", "note")
            if node_type not in VALID_NODE_TYPES:
                node_type = "note"  # Fallback to safe default
            tags = node.get("tags", [])
            if not isinstance(tags, list):
                tags = []
            terms = node.get("terms", [])
            if not isinstance(terms, list):
                terms = []
            # Normalize: lowercase, strip, min 3 chars, max 10 terms
            terms = [str(t).lower().strip() for t in terms if len(str(t).strip()) >= 3][:10]

            valid_nodes.append({
                "content": content,
                "node_type": node_type,
                "tags": [str(t).lower()[:50] for t in tags[:3]],
                "terms": terms,
            })

        return valid_nodes if valid_nodes else None

    except json.JSONDecodeError as je:
        logger.warning("[KnowledgeExtraction] LLM returned invalid JSON: %s", je)
        return None
    except Exception as exc:
        logger.error("[KnowledgeExtraction] Groq call failed: %s", exc)
        return None


def _max_nodes_for_user(client, internal_uid: UUID) -> Optional[int]:
    """Resolve the user's max knowledge nodes (None = unlimited).

    Fails OPEN (returns None) on any error so a transient lookup failure never
    blocks a user's knowledge extraction.
    """
    try:
        from api.entitlements.plan_resolver import PLANS
        from api.entitlements.models import PlanId
        resp = (
            client.table("users").select("plan_id").eq("id", str(internal_uid))
            .maybe_single().execute()
        )
        plan_str = (resp.data.get("plan_id") if resp and resp.data else "free") or "free"
        mapping = {
            "free": PlanId.FREE, "student_pro": PlanId.STUDENT,
            "professional_pro": PlanId.PROFESSIONAL, "power": PlanId.POWER,
            "power_unlimited": PlanId.POWER_UNLIMITED,
        }
        return PLANS[mapping.get(plan_str, PlanId.FREE)].features.max_nodes
    except Exception as exc:
        logger.warning("[KnowledgeExtraction] node-limit lookup failed (%s) — allowing insert", exc)
        return None


async def _insert_knowledge_nodes(
    nodes_data: List[dict],
    transcript_id: UUID,
    user_id: UUID,
    encryption_key: bytes = None,
    weather: Optional[str] = None,
) -> tuple[int, int]:
    """Insert extracted nodes into knowledge_nodes with embeddings.

    Enforces the plan node-limit: inserts up to the cap, then stops. Returns
    (inserted, skipped_due_to_limit). If encryption_key is provided, encrypts
    node content before storage.
    """
    from core.database.connection import get_supabase_client
    from core.database.async_utils import run_sync
    from api.services.embedding_service import get_embedding_service

    client = get_supabase_client()
    embedding_service = get_embedding_service()
    inserted = 0
    skipped_due_to_limit = 0

    # How many more nodes may this user store? None = unlimited (no enforcement).
    max_nodes = _max_nodes_for_user(client, user_id)
    remaining = None
    if max_nodes is not None:
        try:
            cnt = await run_sync(
                lambda: client.table("knowledge_nodes")
                .select("id", count="exact")
                .eq("user_id", str(user_id))
                .eq("is_deleted", False)
                .execute()
            )
            remaining = max(0, max_nodes - (cnt.count or 0))
        except Exception as exc:
            logger.warning("[KnowledgeExtraction] node count failed (%s) — not enforcing limit", exc)
            remaining = None  # fail open — never block knowledge on a count error

    for node in nodes_data:
        if remaining is not None and inserted >= remaining:
            skipped_due_to_limit += 1
            continue
        try:
            content_text = node["content"]
            # Generate embedding from plaintext (embeddings are stored unencrypted)
            embedding = embedding_service.generate_embedding(content_text)

            node_row = {
                "user_id": str(user_id),
                "title": "[encrypted]" if encryption_key else content_text[:100],
                "node_type": node["node_type"],
                "source_transcript_id": str(transcript_id),
                "weather": weather,  # scene weather from the source recording (nullable)
                "embedding": embedding,
                "is_deleted": False,
                "created_at": datetime.utcnow().isoformat(),
                "updated_at": datetime.utcnow().isoformat(),
            }

            # Encrypt content + search terms if key provided
            if encryption_key:
                from core.encryption import encrypt_text, b64_to_bytea_hex
                import base64
                ct, iv, tag = encrypt_text(content_text, encryption_key)
                node_row["encrypted_content"] = b64_to_bytea_hex(base64.b64encode(ct).decode())
                node_row["content_iv"] = b64_to_bytea_hex(base64.b64encode(iv).decode())
                node_row["content_auth_tag"] = b64_to_bytea_hex(base64.b64encode(tag).decode())
                node_row["is_encrypted"] = True
                node_row["content"] = "[encrypted]"  # Placeholder — real content in encrypted_content

                # Encrypt search terms (JSON array → AES-256-GCM)
                terms = node.get("terms", [])
                if terms:
                    terms_json = json.dumps(terms)
                    t_ct, t_iv, t_tag = encrypt_text(terms_json, encryption_key)
                    node_row["encrypted_search_terms"] = b64_to_bytea_hex(base64.b64encode(t_ct).decode())
                    node_row["search_terms_iv"] = b64_to_bytea_hex(base64.b64encode(t_iv).decode())
                    node_row["search_terms_auth_tag"] = b64_to_bytea_hex(base64.b64encode(t_tag).decode())
            else:
                node_row["content"] = content_text

            await run_sync(
                lambda row=node_row: client.table("knowledge_nodes").insert(row).execute()
            )
            inserted += 1

        except Exception as node_exc:
            logger.warning(
                "[KnowledgeExtraction] Failed to insert node for transcript %s: %s",
                transcript_id, node_exc,
            )
            continue

    # Zero encryption key after all nodes processed
    if encryption_key:
        from core.encryption import secure_zero_key
        key_ba = bytearray(encryption_key)
        secure_zero_key(key_ba)

    if skipped_due_to_limit > 0:
        logger.info(
            "[KnowledgeExtraction] %d node(s) skipped (plan node-limit) for transcript %s",
            skipped_due_to_limit, transcript_id,
        )

    return inserted, skipped_due_to_limit


async def _update_extraction_status(transcript_id: UUID, status: str) -> None:
    """Update transcripts.extraction_status (best effort)."""
    from core.database.connection import get_supabase_client
    from core.database.async_utils import run_sync

    client = get_supabase_client()
    update_data = {"extraction_status": status}
    if status == "complete":
        update_data["extraction_completed_at"] = datetime.utcnow().isoformat()

    await run_sync(
        lambda: client.table("transcripts")
        .update(update_data)
        .eq("id", str(transcript_id))
        .execute()
    )

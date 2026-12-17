"""
Daily Knowledge Digest Generator — P1-A1-017

Runs every 15 minutes via scheduler. For each user whose digest is due
(based on preferred_time + timezone), generates a summary push notification.

- Free users: count-based ("You added 3 notes yesterday")
- Paid users: AI summary via Groq
"""

import logging
import os
from datetime import datetime, timedelta, timezone
from uuid import UUID

from core.database.connection import get_supabase_client

logger = logging.getLogger(__name__)


def _is_due(preferred_time: str, tz_name: str, last_sent_at: str | None) -> bool:
    """Check if a user's digest is due based on their preferred time and timezone."""
    try:
        from zoneinfo import ZoneInfo
    except ImportError:
        from backports.zoneinfo import ZoneInfo

    try:
        user_tz = ZoneInfo(tz_name)
    except Exception:
        user_tz = ZoneInfo("UTC")

    now_user = datetime.now(user_tz)
    pref_hour, pref_minute = map(int, preferred_time.split(":")[:2])

    # Only send if current hour matches preferred hour (within 15-min cron window)
    if now_user.hour != pref_hour:
        return False
    if now_user.minute >= pref_minute + 15:
        return False

    # Don't send if already sent today
    if last_sent_at:
        try:
            last = datetime.fromisoformat(last_sent_at.replace("Z", "+00:00"))
            last_user = last.astimezone(user_tz)
            if last_user.date() == now_user.date():
                return False
        except Exception:
            pass

    return True


def _get_knowledge_count(supabase, user_id: str, hours: int = 24) -> int:
    """Count knowledge nodes created in the last N hours for a user."""
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    result = (
        supabase.table("knowledge_nodes")
        .select("id", count="exact")
        .eq("user_id", user_id)
        .eq("is_deleted", False)
        .gte("created_at", since)
        .execute()
    )
    return result.count if result.count is not None else 0


def _is_premium(supabase, user_id: str) -> bool:
    """Check if user has an active premium subscription."""
    result = (
        supabase.table("users")
        .select("subscription_state")
        .eq("id", user_id)
        .limit(1)
        .execute()
    )
    if not result.data:
        return False
    state = result.data[0].get("subscription_state", "free").upper()
    return state in ("ACTIVE", "TRIAL", "GRACE")


async def _generate_ai_summary(nodes_text: str) -> str:
    """Generate a short AI summary of recent knowledge using Groq."""
    try:
        import groq as groq_sdk

        client = groq_sdk.AsyncGroq(api_key=os.getenv("GROQ_API_KEY", ""))
        response = await client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a concise knowledge assistant. Summarize the user's "
                        "recent notes in 1-2 sentences for a push notification. "
                        "Be warm and encouraging. Max 120 characters."
                    ),
                },
                {"role": "user", "content": f"My recent notes:\n{nodes_text}"},
            ],
            max_tokens=60,
            temperature=0.7,
        )
        return response.choices[0].message.content.strip()
    except Exception as exc:
        logger.warning("[DIGEST] Groq AI summary failed: %s", exc)
        return ""


def _get_recent_titles(supabase, user_id: str, hours: int = 24, limit: int = 5) -> list[str]:
    """Get titles of recent knowledge nodes."""
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    result = (
        supabase.table("knowledge_nodes")
        .select("title")
        .eq("user_id", user_id)
        .eq("is_deleted", False)
        .gte("created_at", since)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return [r["title"] for r in (result.data or []) if r.get("title")]


async def generate_digests() -> None:
    """Main cron entry point — generate and send daily digests."""
    try:
        supabase = get_supabase_client(use_service_role=True)

        # Fetch all users with digest enabled
        result = (
            supabase.table("digest_preferences")
            .select("user_id, preferred_time, timezone, last_sent_at")
            .eq("enabled", True)
            .execute()
        )

        if not result.data:
            return

        sent_count = 0
        for pref in result.data:
            user_id = pref["user_id"]
            preferred_time = pref.get("preferred_time", "09:00")
            tz_name = pref.get("timezone", "UTC")
            last_sent_at = pref.get("last_sent_at")

            if not _is_due(preferred_time, tz_name, last_sent_at):
                continue

            count = _get_knowledge_count(supabase, user_id)
            if count == 0:
                continue

            # Build notification content — COUNT-BASED ONLY.
            # Titles are encrypted at rest (stored as the literal "[encrypted]")
            # and the scheduler holds no decryption key, so there is no plaintext
            # to summarize server-side. The old AI-summary path fed "[encrypted]"
            # placeholders to Groq (garbage output, wasted tokens) — removed.
            # An honest count-based look-back is the digest. (_is_premium /
            # _get_recent_titles / _generate_ai_summary are intentionally unused.)
            # Voxara-voice look-back (handoff specs/REVIEW-RESPONSE.md "evening look-back"):
            # warm, lowercase-friendly, honest count, no "Tap to…" command.
            title = "how was today?"
            body = (
                f"You kept {count} note{'s' if count != 1 else ''} today. "
                "A quiet moment to look back whenever you like."
            )

            # Send push notification
            from api.services.notification_service import send_push

            ok = await send_push(
                user_id=UUID(user_id),
                notification_type="daily_digest",
                title=title,
                body=body,
                data={"_category": "daily_digest"},
                max_per_day=1,
            )

            if ok:
                # Update last_sent_at
                supabase.table("digest_preferences").update(
                    {"last_sent_at": datetime.now(timezone.utc).isoformat()}
                ).eq("user_id", user_id).execute()
                sent_count += 1

        if sent_count > 0:
            logger.info("[DIGEST] Sent %d daily digest(s)", sent_count)

    except Exception as exc:
        logger.error("[DIGEST] Failed to generate digests: %s", exc)

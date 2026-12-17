"""
Notification Service — Track 42 Phase 42.1

Sends push notifications via the Expo Push API.
Handles rate limiting (max 1 per type per user per day) and logging.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta
from typing import Optional
from uuid import UUID

import httpx

from core.database.connection import get_supabase_client
from core.database.async_utils import run_sync

logger = logging.getLogger(__name__)

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"


# ============================================================================
# RATE LIMITING
# ============================================================================

def _check_rate_limit(
    supabase,
    user_id: UUID,
    notification_type: str,
    max_per_day: int = 1,
) -> bool:
    """Return True if sending is allowed (under rate limit)."""
    since = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    resp = (
        supabase.table("notification_log")
        .select("id", count="exact")
        .eq("user_id", str(user_id))
        .eq("notification_type", notification_type)
        .gte("sent_at", since)
        .is_("error", "null")
        .execute()
    )
    count = resp.count if resp.count is not None else 0
    return count < max_per_day


def _log_notification(
    supabase,
    user_id: UUID,
    notification_type: str,
    title: str,
    body: str,
    error: Optional[str] = None,
) -> None:
    """Write a row to notification_log."""
    supabase.table("notification_log").insert({
        "user_id": str(user_id),
        "notification_type": notification_type,
        "title": title,
        "body": body or "",
        "error": error,
    }).execute()


# ============================================================================
# TOKEN HELPERS
# ============================================================================

def get_active_tokens(supabase, user_id: UUID) -> list[str]:
    """Return all active Expo push tokens for a user."""
    resp = (
        supabase.table("push_tokens")
        .select("token")
        .eq("user_id", str(user_id))
        .eq("is_active", True)
        .execute()
    )
    return [r["token"] for r in (resp.data or [])]


# ============================================================================
# SEND
# ============================================================================

async def send_push(
    user_id: UUID,
    notification_type: str,
    title: str,
    body: str,
    data: Optional[dict] = None,
    max_per_day: int = 1,
) -> bool:
    """
    Send a push notification to a user.

    Returns True if sent successfully, False if rate-limited or failed.
    Non-fatal — never raises.
    """
    try:
        supabase = await run_sync(get_supabase_client)

        # Rate limit check
        if not _check_rate_limit(supabase, user_id, notification_type, max_per_day):
            logger.info(
                "[Notifications] Rate-limited %s for user %s",
                notification_type, user_id,
            )
            return False

        tokens = get_active_tokens(supabase, user_id)
        if not tokens:
            logger.debug("[Notifications] No active tokens for user %s", user_id)
            return False

        # Extract optional iOS fields from data, keep remaining as payload
        payload = dict(data or {})
        subtitle = payload.pop("_subtitle", None)
        category = payload.pop("_category", None)

        # Build messages (one per token)
        messages = []
        for token in tokens:
            msg: dict = {
                "to": token,
                "title": title,
                "body": body,
                "sound": "default",
                "data": payload,
            }
            if subtitle:
                msg["subtitle"] = subtitle
            if category:
                msg["categoryId"] = category
            messages.append(msg)

        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(EXPO_PUSH_URL, json=messages)

        if resp.status_code == 200:
            result = resp.json()
            # Check for DeviceNotRegistered errors — deactivate stale tokens
            for i, ticket in enumerate(result.get("data", [])):
                if ticket.get("status") == "error":
                    detail = ticket.get("details", {})
                    if detail.get("error") == "DeviceNotRegistered":
                        _deactivate_token(supabase, tokens[i])
                        logger.info(
                            "[Notifications] Deactivated stale token for user %s",
                            user_id,
                        )

            _log_notification(supabase, user_id, notification_type, title, body)
            logger.info(
                "[Notifications] Sent %s to user %s (%d tokens)",
                notification_type, user_id, len(tokens),
            )
            return True
        else:
            error_msg = f"Expo API {resp.status_code}: {resp.text[:200]}"
            _log_notification(
                supabase, user_id, notification_type, title, body, error=error_msg,
            )
            logger.warning("[Notifications] %s", error_msg)
            return False

    except Exception as exc:
        logger.error("[Notifications] Failed to send %s: %s", notification_type, exc)
        try:
            supabase = await run_sync(get_supabase_client)
            _log_notification(
                supabase, user_id, notification_type, title, body,
                error=str(exc)[:500],
            )
        except Exception:
            pass
        return False


def _deactivate_token(supabase, token: str) -> None:
    """Mark a push token as inactive (device unregistered)."""
    supabase.table("push_tokens").update(
        {"is_active": False, "updated_at": datetime.now(timezone.utc).isoformat()}
    ).eq("token", token).execute()


async def send_bulk_push(
    user_ids: list[UUID],
    notification_type: str,
    title: str,
    body: str,
    data: Optional[dict] = None,
    max_per_day: int = 1,
) -> int:
    """Send push to multiple users. Returns count of successful sends."""
    sent = 0
    for uid in user_ids:
        if await send_push(uid, notification_type, title, body, data, max_per_day):
            sent += 1
    return sent

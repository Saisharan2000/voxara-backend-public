"""
Notifications Router — Track 42 Phase 42.1

POST   /notifications/token      — Register/update push token
PATCH  /notifications/preference — Toggle is_active
DELETE /notifications/token      — Unregister on logout
POST   /notifications/test       — Send test notification (dev/staging)
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from enum import Enum

from api.dependencies import get_current_user_id
from core.database.connection import get_supabase_client
from core.database.async_utils import run_sync

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/notifications", tags=["Notifications"])


# ============================================================================
# MODELS
# ============================================================================

class RegisterTokenRequest(BaseModel):
    token: str = Field(..., min_length=10, description="Expo push token (ExponentPushToken[...])")
    device_type: Optional[str] = Field(None, pattern="^(ios|android)$")
    timezone: Optional[str] = Field(None, max_length=100, description="IANA timezone e.g. Asia/Kolkata")


class PreferenceRequest(BaseModel):
    is_active: bool = Field(..., description="Enable or disable push notifications")


# ============================================================================
# HELPER — resolve internal user ID
# ============================================================================

def _resolve_internal_user_id(supabase, auth_user_id: UUID) -> Optional[UUID]:
    """Translate Supabase auth UUID to internal users.id."""
    resp = (
        supabase.table("users")
        .select("id")
        .eq("supabase_user_id", str(auth_user_id))
        .maybe_single()
        .execute()
    )
    if resp and resp.data:
        return UUID(resp.data["id"])
    return None


# ============================================================================
# ENDPOINTS
# ============================================================================

@router.post("/token", status_code=status.HTTP_200_OK)
async def register_token(
    body: RegisterTokenRequest,
    user_id: UUID = Depends(get_current_user_id),
):
    """Register or update a push token for the authenticated user."""
    supabase = await run_sync(get_supabase_client)
    internal_id = _resolve_internal_user_id(supabase, user_id)
    if not internal_id:
        raise HTTPException(status_code=404, detail="User not found")

    # Upsert — if token already exists for this user, update it
    now = datetime.now(timezone.utc).isoformat()
    supabase.table("push_tokens").upsert(
        {
            "user_id": str(internal_id),
            "token": body.token,
            "device_type": body.device_type,
            "is_active": True,
            "timezone": body.timezone or "UTC",
            "updated_at": now,
        },
        on_conflict="user_id,token",
    ).execute()

    logger.info("[Notifications] Token registered for user %s", internal_id)
    return {"status": "ok"}


@router.patch("/preference", status_code=status.HTTP_200_OK)
async def update_preference(
    body: PreferenceRequest,
    user_id: UUID = Depends(get_current_user_id),
):
    """Toggle push notifications on or off for the authenticated user."""
    supabase = await run_sync(get_supabase_client)
    internal_id = _resolve_internal_user_id(supabase, user_id)
    if not internal_id:
        raise HTTPException(status_code=404, detail="User not found")

    now = datetime.now(timezone.utc).isoformat()
    supabase.table("push_tokens").update(
        {"is_active": body.is_active, "updated_at": now}
    ).eq("user_id", str(internal_id)).execute()

    logger.info(
        "[Notifications] Preference updated for user %s: is_active=%s",
        internal_id, body.is_active,
    )
    return {"status": "ok", "is_active": body.is_active}


@router.delete("/token", status_code=status.HTTP_200_OK)
async def unregister_token(
    body: RegisterTokenRequest,
    user_id: UUID = Depends(get_current_user_id),
):
    """Unregister a push token (called on logout)."""
    supabase = await run_sync(get_supabase_client)
    internal_id = _resolve_internal_user_id(supabase, user_id)
    if not internal_id:
        raise HTTPException(status_code=404, detail="User not found")

    supabase.table("push_tokens").delete().eq(
        "user_id", str(internal_id)
    ).eq("token", body.token).execute()

    logger.info("[Notifications] Token unregistered for user %s", internal_id)
    return {"status": "ok"}


# ============================================================================
# TEST ENDPOINT — Send sample notifications
# ============================================================================

class TestNotificationType(str, Enum):
    knowledge_ready = "knowledge_ready"
    credit_low = "credit_low"
    welcome = "welcome"
    all = "all"


# Sample notifications — Voxara human voice
# (handoff specs/REVIEW-RESPONSE.md §3: speak like a person who knows you,
#  lowercase-friendly, no system words, no streak/guilt or countdown urgency.)
_TEST_NOTIFICATIONS = {
    "knowledge_ready": {
        "title": "your note's all set",
        "body": "Lexi tidied up what you just said \u2014 come see.",
        "data": {
            "_subtitle": "from Lexi",
            "_category": "knowledge_ready",
        },
    },
    "credit_low": {
        "title": "one little thing\u2026",
        "body": "Lexi's nearly out of room to chat this month. More any time you like.",
        "data": {
            "_subtitle": "from Lexi",
            "_category": "credit_low",
        },
    },
    "welcome": {
        "title": "got a minute?",
        "body": "Say what's on your mind \u2014 even a sentence counts.",
        "data": {
            "_subtitle": "welcome to Voxara",
            "_category": "welcome",
        },
    },
}


@router.post("/test", status_code=status.HTTP_200_OK)
async def send_test_notification(
    notification_type: TestNotificationType = Query(
        default=TestNotificationType.all,
        description="Type of test notification to send (or 'all' for every type)",
    ),
    user_id: UUID = Depends(get_current_user_id),
):
    """
    Send test notification(s) to the authenticated user's device.

    Use `?notification_type=all` to send all types with a 1-second delay between each.
    Bypasses rate limits.
    """
    from api.services.notification_service import send_push
    import asyncio

    supabase = await run_sync(get_supabase_client)
    internal_id = _resolve_internal_user_id(supabase, user_id)
    if not internal_id:
        raise HTTPException(status_code=404, detail="User not found")

    types_to_send = (
        list(_TEST_NOTIFICATIONS.keys())
        if notification_type == TestNotificationType.all
        else [notification_type.value]
    )

    results = {}
    for ntype in types_to_send:
        notif = _TEST_NOTIFICATIONS[ntype]
        ok = await send_push(
            user_id=internal_id,
            notification_type=f"test_{ntype}",
            title=notif["title"],
            body=notif["body"],
            data=dict(notif.get("data", {})),
            max_per_day=99,  # bypass rate limit for tests
        )
        results[ntype] = "sent" if ok else "failed (no token?)"
        if len(types_to_send) > 1:
            await asyncio.sleep(1.5)  # stagger so each appears separately

    return {"status": "ok", "results": results}


# ============================================================================
# DIGEST PREFERENCES — P1-A1-017
# ============================================================================

class DigestPreferencesResponse(BaseModel):
    enabled: bool = True
    preferred_time: str = "09:00"
    timezone: str = "UTC"
    last_sent_at: Optional[str] = None


class DigestPreferencesUpdate(BaseModel):
    enabled: Optional[bool] = None
    preferred_time: Optional[str] = None
    timezone: Optional[str] = None


@router.get(
    "/digest/preferences",
    response_model=DigestPreferencesResponse,
    summary="Get digest notification preferences",
)
async def get_digest_preferences(
    user_id: UUID = Depends(get_current_user_id),
):
    supabase = await run_sync(get_supabase_client)
    internal_id = _resolve_internal_user_id(supabase, user_id)
    if not internal_id:
        raise HTTPException(status_code=404, detail="User not found")

    result = (
        supabase.table("digest_preferences")
        .select("*")
        .eq("user_id", str(internal_id))
        .limit(1)
        .execute()
    )

    if not result.data:
        return DigestPreferencesResponse()

    row = result.data[0]
    return DigestPreferencesResponse(
        enabled=row.get("enabled", True),
        preferred_time=row.get("preferred_time", "09:00"),
        timezone=row.get("timezone", "UTC"),
        last_sent_at=row.get("last_sent_at"),
    )


@router.patch(
    "/digest/preferences",
    response_model=DigestPreferencesResponse,
    summary="Update digest notification preferences",
)
async def update_digest_preferences(
    body: DigestPreferencesUpdate,
    user_id: UUID = Depends(get_current_user_id),
):
    supabase = await run_sync(get_supabase_client)
    internal_id = _resolve_internal_user_id(supabase, user_id)
    if not internal_id:
        raise HTTPException(status_code=404, detail="User not found")

    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update")

    row = {"user_id": str(internal_id), **updates}
    result = (
        supabase.table("digest_preferences")
        .upsert(row, on_conflict="user_id")
        .execute()
    )

    data = result.data[0] if result.data else row
    return DigestPreferencesResponse(
        enabled=data.get("enabled", True),
        preferred_time=data.get("preferred_time", "09:00"),
        timezone=data.get("timezone", "UTC"),
        last_sent_at=data.get("last_sent_at"),
    )


@router.post(
    "/digest/generate",
    status_code=status.HTTP_200_OK,
    summary="Trigger digest generation (cron or manual)",
)
async def trigger_digest_generation():
    """
    Trigger digest generation for all due users.
    Called by APScheduler cron job or manually for testing.
    No auth required — internal endpoint.
    """
    from core.jobs.digest_generator import generate_digests
    await generate_digests()
    return {"status": "ok"}


# ============================================================================
# RICH-MOMENT TYPE PREFERENCES (spec 09-notifications)
# ============================================================================

class NotificationTypePref(BaseModel):
    notification_type: str
    label: str
    is_enabled: bool


class NotificationTypePrefsResponse(BaseModel):
    preferences: list[NotificationTypePref]


class NotificationTypeUpdate(BaseModel):
    is_enabled: bool = Field(..., description="Enable or disable this rich-moment type")


@router.get(
    "/preferences",
    response_model=NotificationTypePrefsResponse,
    summary="Get per-type rich-moment notification preferences",
)
async def get_type_preferences(user_id: UUID = Depends(get_current_user_id)):
    """Every rich-moment type with the user's effective on/off (stored override
    or the registry default)."""
    from core.jobs.rich_moments import RICH_MOMENT_TYPES

    supabase = await run_sync(get_supabase_client)
    internal_id = _resolve_internal_user_id(supabase, user_id)
    if not internal_id:
        raise HTTPException(status_code=404, detail="User not found")

    stored: dict[str, bool] = {}
    resp = (
        supabase.table("notification_type_preferences")
        .select("notification_type, is_enabled")
        .eq("user_id", str(internal_id))
        .execute()
    )
    for r in resp.data or []:
        stored[r["notification_type"]] = bool(r["is_enabled"])

    prefs = [
        NotificationTypePref(
            notification_type=t,
            label=cfg["label"],
            is_enabled=stored.get(t, cfg["default_enabled"]),
        )
        for t, cfg in RICH_MOMENT_TYPES.items()
    ]
    return NotificationTypePrefsResponse(preferences=prefs)


@router.patch(
    "/preferences/{notification_type}",
    response_model=NotificationTypePref,
    summary="Toggle a single rich-moment notification type",
)
async def update_type_preference(
    notification_type: str,
    body: NotificationTypeUpdate,
    user_id: UUID = Depends(get_current_user_id),
):
    from core.jobs.rich_moments import RICH_MOMENT_TYPES

    if notification_type not in RICH_MOMENT_TYPES:
        raise HTTPException(status_code=400, detail="Unknown notification type")

    supabase = await run_sync(get_supabase_client)
    internal_id = _resolve_internal_user_id(supabase, user_id)
    if not internal_id:
        raise HTTPException(status_code=404, detail="User not found")

    now = datetime.now(timezone.utc).isoformat()
    supabase.table("notification_type_preferences").upsert(
        {
            "user_id": str(internal_id),
            "notification_type": notification_type,
            "is_enabled": body.is_enabled,
            "updated_at": now,
        },
        on_conflict="user_id,notification_type",
    ).execute()

    logger.info(
        "[Notifications] Type pref updated for user %s: %s=%s",
        internal_id, notification_type, body.is_enabled,
    )
    return NotificationTypePref(
        notification_type=notification_type,
        label=RICH_MOMENT_TYPES[notification_type]["label"],
        is_enabled=body.is_enabled,
    )

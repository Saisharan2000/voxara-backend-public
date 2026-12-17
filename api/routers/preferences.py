"""
Preferences Router — v1.0 Cross-Device Streak Sync (Premium)

GET  /users/preferences  — fetch streak + notification preferences
PATCH /users/preferences — update streak + notification preferences

Premium feature: free tier streak is device-local only.
"""

import logging
from uuid import UUID
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.dependencies import get_current_user_id
from auth.client import get_supabase_admin
from core.database.async_utils import run_sync

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/users", tags=["preferences"])


class PreferencesResponse(BaseModel):
    current_streak: int = 0
    longest_streak: int = 0
    last_recording_date: Optional[str] = None
    daily_prompts_enabled: bool = False
    reminder_hour: int = 8
    reminder_minute: int = 0
    discovery_channel: Optional[str] = None


class PreferencesUpdate(BaseModel):
    current_streak: Optional[int] = None
    longest_streak: Optional[int] = None
    last_recording_date: Optional[str] = None
    daily_prompts_enabled: Optional[bool] = None
    reminder_hour: Optional[int] = None
    reminder_minute: Optional[int] = None
    discovery_channel: Optional[str] = None


# Fields that require premium subscription to update
_PREMIUM_FIELDS = {
    "current_streak", "longest_streak", "last_recording_date",
    "daily_prompts_enabled", "reminder_hour", "reminder_minute",
}


def _resolve_internal_user_id(supabase, supabase_uid: UUID) -> str:
    """Resolve supabase auth UID to internal users.id."""
    result = (
        supabase.table("users")
        .select("id")
        .eq("supabase_user_id", str(supabase_uid))
        .limit(1)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="User not found")
    return result.data[0]["id"]


def _is_premium(supabase, internal_id: str) -> bool:
    """Check if user has an active premium subscription."""
    result = (
        supabase.table("users")
        .select("subscription_state")
        .eq("id", internal_id)
        .limit(1)
        .execute()
    )
    if not result.data:
        return False
    state = result.data[0].get("subscription_state", "free").upper()
    return state in ("ACTIVE", "TRIAL", "GRACE")


@router.get(
    "/preferences",
    response_model=PreferencesResponse,
    summary="Get user preferences (Premium: cross-device streak sync)",
)
async def get_preferences(
    user_id: UUID = Depends(get_current_user_id),
) -> PreferencesResponse:
    supabase = get_supabase_admin()

    def _fetch():
        internal_id = _resolve_internal_user_id(supabase, user_id)
        if not _is_premium(supabase, internal_id):
            raise HTTPException(
                status_code=403,
                detail="Cross-device sync requires a Premium subscription",
            )
        result = (
            supabase.table("user_preferences")
            .select("*")
            .eq("user_id", internal_id)
            .limit(1)
            .execute()
        )
        return result.data[0] if result.data else None

    row = await run_sync(_fetch)

    if not row:
        return PreferencesResponse()

    return _row_to_response(row)


def _row_to_response(row: dict) -> PreferencesResponse:
    return PreferencesResponse(
        current_streak=row.get("current_streak", 0),
        longest_streak=row.get("longest_streak", 0),
        last_recording_date=row.get("last_recording_date"),
        daily_prompts_enabled=row.get("daily_prompts_enabled", False),
        reminder_hour=row.get("reminder_hour", 8),
        reminder_minute=row.get("reminder_minute", 0),
        discovery_channel=row.get("discovery_channel"),
    )


@router.patch(
    "/preferences",
    response_model=PreferencesResponse,
    summary="Update user preferences (Premium required for streak fields)",
)
async def update_preferences(
    body: PreferencesUpdate,
    user_id: UUID = Depends(get_current_user_id),
) -> PreferencesResponse:
    supabase = get_supabase_admin()

    def _upsert():
        internal_id = _resolve_internal_user_id(supabase, user_id)

        # Build update payload (only non-None fields)
        updates = {k: v for k, v in body.model_dump().items() if v is not None}
        if not updates:
            raise HTTPException(status_code=400, detail="No fields to update")

        # Premium gate only for streak/reminder fields
        if updates.keys() & _PREMIUM_FIELDS:
            if not _is_premium(supabase, internal_id):
                raise HTTPException(
                    status_code=403,
                    detail="Cross-device sync requires a Premium subscription",
                )

        # Upsert: insert if not exists, update if exists
        row = {
            "user_id": internal_id,
            **updates,
        }
        result = (
            supabase.table("user_preferences")
            .upsert(row, on_conflict="user_id")
            .execute()
        )
        return result.data[0] if result.data else row

    row = await run_sync(_upsert)

    return _row_to_response(row)

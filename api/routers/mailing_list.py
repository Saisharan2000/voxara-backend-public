"""
Mailing-list opt-in Router — CP2 growth lever.

Users opt into a mailing list and receive +50 Lexi questions/month while
subscribed (active = opted_in_at set AND unsubscribed_at IS NULL). The +50 bonus
itself is applied in api/routers/lexi.py `_consume_lexi_quota`; this router only
manages the subscriber row.

Endpoints:
  POST   /mailing-list/subscribe  (auth; body {email}) → upsert the user's row
  DELETE /mailing-list/subscribe  (auth)               → set unsubscribed_at=now
  GET    /mailing-list/status     (auth)                → {subscribed: bool}

Storage: mailing_list_subscribers (migration 053). user_id is the INTERNAL
public.users.id (NOT the auth uid) — resolved the same way feedback.py does.
email is PII and lives only in this restricted table (never in knowledge_nodes).
Double-opt-in confirmation email is DEFERRED to v2.0 email infra; the +50 is
granted immediately on in-app opt-in.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field

from api.dependencies import get_current_user_id
from core.database.connection import get_supabase_client
from core.database.async_utils import run_sync

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/mailing-list", tags=["Mailing List"])


# ============================================================================
# MODELS
# ============================================================================

class SubscribeRequest(BaseModel):
    """Request body for POST /mailing-list/subscribe."""

    email: EmailStr = Field(..., description="Email to add to the mailing list")


class SubscribeResponse(BaseModel):
    """Response body for POST /mailing-list/subscribe."""

    subscribed: bool = True
    message: str = "You're on the list. Enjoy +50 Lexi questions every month."


class UnsubscribeResponse(BaseModel):
    """Response body for DELETE /mailing-list/subscribe."""

    subscribed: bool = False
    message: str = "You've been unsubscribed."


class StatusResponse(BaseModel):
    """Response body for GET /mailing-list/status."""

    subscribed: bool


# ============================================================================
# HELPERS
# ============================================================================

async def _resolve_internal_user_id(supabase, user_id: UUID) -> Optional[str]:
    """
    Resolve the INTERNAL users.id from the auth UID.

    get_current_user_id() returns the Supabase auth UID, which maps to
    users.supabase_user_id; the mailing_list_subscribers.user_id FK points at
    users.id. Mirrors the resolution in feedback.py.
    """
    try:
        result = await run_sync(
            lambda: supabase.table("users")
            .select("id")
            .eq("supabase_user_id", str(user_id))
            .limit(1)
            .execute()
        )
        if result.data:
            return result.data[0].get("id")
    except Exception as exc:
        logger.warning("[MailingList] Could not resolve internal user_id: %s", exc)
    return None


# ============================================================================
# ENDPOINTS
# ============================================================================

@router.post("/subscribe", response_model=SubscribeResponse)
async def subscribe(
    body: SubscribeRequest,
    user_id: UUID = Depends(get_current_user_id),
) -> SubscribeResponse:
    """
    Opt the current user into the mailing list (upsert, one row per user).

    Sets email, opted_in_at=now, unsubscribed_at=null. Re-subscribing after an
    unsubscribe re-activates the same row.
    """
    supabase = get_supabase_client(use_service_role=True)
    now = datetime.now(timezone.utc)

    internal_user_id = await _resolve_internal_user_id(supabase, user_id)
    if not internal_user_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User profile not found.",
        )

    record = {
        "user_id": internal_user_id,
        "email": str(body.email),
        "opted_in_at": now.isoformat(),
        "unsubscribed_at": None,
        "updated_at": now.isoformat(),
    }

    try:
        # Upsert on the unique user_id index — one row per user, re-activates on re-subscribe.
        await run_sync(
            lambda: supabase.table("mailing_list_subscribers")
            .upsert(record, on_conflict="user_id")
            .execute()
        )
    except Exception as exc:
        logger.error("[MailingList] Subscribe upsert failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Unable to subscribe. Please try again.",
        ) from exc

    logger.info("[MailingList] user=%s subscribed", user_id)
    return SubscribeResponse()


@router.delete("/subscribe", response_model=UnsubscribeResponse)
async def unsubscribe(
    user_id: UUID = Depends(get_current_user_id),
) -> UnsubscribeResponse:
    """
    Unsubscribe the current user (keeps the row, sets unsubscribed_at=now).

    Revokes the +50 Lexi bonus. Idempotent — a no-op if no row / already unsubscribed.
    """
    supabase = get_supabase_client(use_service_role=True)
    now = datetime.now(timezone.utc)

    internal_user_id = await _resolve_internal_user_id(supabase, user_id)
    if not internal_user_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User profile not found.",
        )

    try:
        await run_sync(
            lambda: supabase.table("mailing_list_subscribers")
            .update({"unsubscribed_at": now.isoformat(), "updated_at": now.isoformat()})
            .eq("user_id", internal_user_id)
            .execute()
        )
    except Exception as exc:
        logger.error("[MailingList] Unsubscribe failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Unable to unsubscribe. Please try again.",
        ) from exc

    logger.info("[MailingList] user=%s unsubscribed", user_id)
    return UnsubscribeResponse()


@router.get("/status", response_model=StatusResponse)
async def get_status(
    user_id: UUID = Depends(get_current_user_id),
) -> StatusResponse:
    """
    Return whether the current user is an ACTIVE subscriber
    (a row exists with opted_in_at set AND unsubscribed_at IS NULL).
    """
    supabase = get_supabase_client(use_service_role=True)

    internal_user_id = await _resolve_internal_user_id(supabase, user_id)
    if not internal_user_id:
        # No profile → treat as not subscribed rather than erroring on a read.
        return StatusResponse(subscribed=False)

    try:
        result = await run_sync(
            lambda: supabase.table("mailing_list_subscribers")
            .select("opted_in_at, unsubscribed_at")
            .eq("user_id", internal_user_id)
            .is_("unsubscribed_at", "null")
            .limit(1)
            .execute()
        )
        subscribed = bool(result.data) and result.data[0].get("opted_in_at") is not None
    except Exception as exc:
        logger.warning("[MailingList] Status check failed: %s", exc)
        subscribed = False

    return StatusResponse(subscribed=subscribed)

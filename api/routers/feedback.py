"""
Feedback Router — Phase 23.1 + P1-A1-015

POST /feedback — accept in-app user feedback and store it in Supabase.
PATCH /feedback/{id}/status — founder-only status updates with email notification.

Rate limit: 5 submissions per user per UTC day.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from enum import Enum
from typing import Optional
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.dependencies import get_current_user_id
from core.database.connection import get_supabase_client
from core.database.async_utils import run_sync

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/feedback", tags=["Feedback"])

# Maximum feedback submissions per user per UTC calendar day
DAILY_LIMIT = 5


# ============================================================================
# MODELS
# ============================================================================

class FeedbackType(str, Enum):
    BUG = "bug"
    FEATURE = "feature"
    PRAISE = "praise"
    OTHER = "other"


class SeverityLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class FeedbackRequest(BaseModel):
    """Request body for POST /feedback."""

    feedback_type: FeedbackType = Field(..., description="Category of feedback")
    subject: Optional[str] = Field(
        None,
        min_length=1,
        max_length=200,
        description="Short summary / subject line",
    )
    message: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="User feedback message (detailed description)",
    )
    severity: Optional[SeverityLevel] = Field(
        None,
        description="Severity level (primarily for bug reports)",
    )
    context: Optional[str] = Field(
        None,
        max_length=100,
        description="Screen / context hint from the app (e.g. 'settings')",
    )
    app_version: Optional[str] = Field(
        None,
        max_length=32,
        description="App version string from the client (e.g. '1.0.0')",
    )
    device_info: Optional[dict] = Field(
        None,
        description="Auto-captured device info (OS, model, screen, etc.)",
    )
    screenshots: Optional[list[str]] = Field(
        None,
        max_length=2,
        description="Up to 2 base64-encoded screenshot data URIs (optional)",
    )


class FeedbackStatusUpdate(BaseModel):
    """Request body for PATCH /feedback/{id}/status."""

    status: str = Field(..., description="New status: open, in_progress, resolved, closed")
    admin_note: Optional[str] = Field(None, max_length=1000, description="Optional note to include in email")


class FeedbackResponse(BaseModel):
    """Response body for POST /feedback."""

    id: UUID
    created_at: datetime
    message: str = "Feedback received. Thank you!"


class FeedbackStatusResponse(BaseModel):
    """Response body for PATCH /feedback/{id}/status."""

    id: UUID
    status: str
    email_sent: bool


# ============================================================================
# ENDPOINTS
# ============================================================================

@router.post("", response_model=FeedbackResponse, status_code=status.HTTP_201_CREATED)
async def submit_feedback(
    body: FeedbackRequest,
    user_id: UUID = Depends(get_current_user_id),
) -> FeedbackResponse:
    """
    Submit in-app feedback.

    Stores a row in the user_feedback table and returns a confirmation.
    Rate limited to DAILY_LIMIT submissions per user per UTC day.
    """
    supabase = get_supabase_client()
    now = datetime.now(timezone.utc)

    # ---- Resolve internal user ID from auth UID --------------------------
    # user_feedback.user_id has FK to users(id), but get_current_user_id()
    # returns the Supabase auth UID which maps to users.supabase_user_id.
    internal_user_id: Optional[str] = None
    plan_tier: Optional[str] = None
    uid_str = str(user_id)
    try:
        user_result = await run_sync(
            lambda: supabase.table("users")
            .select("id")
            .eq("supabase_user_id", uid_str)
            .limit(1)
            .execute()
        )
        if user_result.data:
            internal_user_id = user_result.data[0].get("id")
    except Exception as exc:
        logger.warning("[Feedback] Could not resolve internal user_id: %s", exc)

    # Auto-sync: create missing users row for pre-fix signups
    if not internal_user_id:
        try:
            from auth.client import get_supabase_admin
            admin = get_supabase_admin()
            auth_user = admin.auth.admin.get_user_by_id(uid_str)
            email = auth_user.user.email if auth_user and auth_user.user else f"unknown-{uid_str}@placeholder"
            insert_result = await run_sync(
                lambda: admin.table("users").insert({
                    "supabase_user_id": uid_str,
                    "email": email,
                    "is_active": True,
                }).execute()
            )
            if insert_result.data:
                internal_user_id = insert_result.data[0].get("id")
                logger.info("[Feedback] Auto-created users row for %s", uid_str)
        except Exception as exc:
            logger.error("[Feedback] Auto-create users row failed: %s", exc)

    if not internal_user_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User profile not found.",
        )

    # ---- Resolve plan tier from user_profiles ----------------------------
    # user_profiles.user_id stores the auth UID (not internal users.id)
    try:
        profile_result = await run_sync(
            lambda: supabase.table("user_profiles")
            .select("plan_type")
            .eq("user_id", str(user_id))
            .limit(1)
            .execute()
        )
        if profile_result.data:
            plan_tier = profile_result.data[0].get("plan_type")
    except Exception as exc:
        logger.warning("[Feedback] Could not resolve plan_tier: %s", exc)

    # ---- Rate limit check -----------------------------------------------
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    try:
        count_result = await run_sync(
            lambda: supabase.table("user_feedback")
            .select("id", count="exact")
            .eq("user_id", internal_user_id)
            .gte("created_at", today_start)
            .execute()
        )
        daily_count = count_result.count if count_result.count is not None else 0
    except Exception as exc:
        logger.error("[Feedback] Rate-limit check failed: %s", exc, exc_info=True)
        daily_count = 0  # fail open — let the insert proceed

    if daily_count >= DAILY_LIMIT:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded. Maximum {DAILY_LIMIT} feedback submissions per day.",
        )

    # ---- Insert ---------------------------------------------------------
    feedback_id = uuid4()

    record = {
        "id": str(feedback_id),
        "user_id": internal_user_id,
        "feedback_type": body.feedback_type.value,
        "subject": body.subject,
        "message": body.message,
        "severity": body.severity.value if body.severity else None,
        "context": body.context,
        "app_version": body.app_version,
        "device_info": body.device_info,
        "screenshots": body.screenshots,
        "plan_tier": plan_tier,
        "processed": False,
        "created_at": now.isoformat(),
    }

    try:
        result = await run_sync(lambda: supabase.table("user_feedback").insert(record).execute())

        if not result.data:
            raise RuntimeError("Insert returned no data")

    except Exception as exc:
        logger.error("[Feedback] Insert failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Unable to send feedback. Please try again.",
        ) from exc

    logger.info(
        "[Feedback] user=%s type=%s context=%s plan=%s",
        user_id,
        body.feedback_type.value,
        body.context,
        plan_tier,
    )

    # ---- Send confirmation email (best-effort) ----------------------------
    try:
        from auth.client import get_supabase_admin
        admin = get_supabase_admin()
        auth_user = admin.auth.admin.get_user_by_id(uid_str)
        user_email = auth_user.user.email if auth_user and auth_user.user else None
        if user_email:
            from core.email.ses import send_feedback_confirmation
            send_feedback_confirmation(user_email, body.feedback_type.value, body.subject)
    except Exception as exc:
        logger.warning("[Feedback] Confirmation email failed (non-blocking): %s", exc)

    return FeedbackResponse(id=feedback_id, created_at=now)


# ============================================================================
# STATUS UPDATE (FOUNDER-ONLY)
# ============================================================================

VALID_STATUSES = {"open", "in_progress", "resolved", "closed"}


@router.patch("/{feedback_id}/status", response_model=FeedbackStatusResponse)
async def update_feedback_status(
    feedback_id: UUID,
    body: FeedbackStatusUpdate,
    user_id: UUID = Depends(get_current_user_id),
) -> FeedbackStatusResponse:
    """
    Update feedback status and notify the user via email.

    Restricted to founder role (checked via user_profiles.role).
    """
    if body.status not in VALID_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid status. Must be one of: {', '.join(sorted(VALID_STATUSES))}",
        )

    supabase = get_supabase_client(use_service_role=True)
    uid_str = str(user_id)

    # ---- Check founder role -----------------------------------------------
    try:
        profile = await run_sync(
            lambda: supabase.table("user_profiles")
            .select("role")
            .eq("user_id", uid_str)
            .limit(1)
            .execute()
        )
        role = profile.data[0].get("role") if profile.data else None
        if role != "founder":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Founder access required")
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("[Feedback] Role check failed: %s", exc)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    # ---- Fetch existing feedback row --------------------------------------
    fid = str(feedback_id)
    try:
        row_result = await run_sync(
            lambda: supabase.table("user_feedback")
            .select("id, user_id, feedback_type, subject, status")
            .eq("id", fid)
            .maybe_single()
            .execute()
        )
    except Exception as exc:
        logger.error("[Feedback] Fetch failed: %s", exc)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Database error")

    if not row_result or not row_result.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feedback not found")

    row = row_result.data

    # ---- Update status ----------------------------------------------------
    now = datetime.now(timezone.utc)
    update_data: dict = {"status": body.status}
    if body.status == "resolved":
        update_data["resolved_at"] = now.isoformat()
    if body.admin_note:
        update_data["admin_note"] = body.admin_note

    await run_sync(
        lambda: supabase.table("user_feedback")
        .update(update_data)
        .eq("id", fid)
        .execute()
    )

    # ---- Email the user (best-effort) -------------------------------------
    email_sent = False
    if body.status in ("in_progress", "resolved", "closed"):
        try:
            feedback_user_id = row["user_id"]
            user_row = await run_sync(
                lambda: supabase.table("users")
                .select("supabase_user_id")
                .eq("id", feedback_user_id)
                .limit(1)
                .execute()
            )
            if user_row.data:
                auth_uid = user_row.data[0]["supabase_user_id"]
                from auth.client import get_supabase_admin
                admin = get_supabase_admin()
                auth_user = admin.auth.admin.get_user_by_id(auth_uid)
                user_email = auth_user.user.email if auth_user and auth_user.user else None
                if user_email:
                    from core.email.ses import send_feedback_status_update
                    result = send_feedback_status_update(
                        user_email,
                        row["feedback_type"],
                        body.status,
                        body.admin_note,
                        row.get("subject"),
                    )
                    email_sent = result is not None
        except Exception as exc:
            logger.warning("[Feedback] Status email failed (non-blocking): %s", exc)

    logger.info("[Feedback] Status updated id=%s status=%s email_sent=%s", fid, body.status, email_sent)

    return FeedbackStatusResponse(id=feedback_id, status=body.status, email_sent=email_sent)

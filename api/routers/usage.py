"""
Usage Router — A5: User-facing usage & limits.

GET /usage/summary:
  Returns plan tier, usage counters, limits, and period reset date
  for the authenticated user. Called by SubscriptionScreen.
"""
import logging
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from api.dependencies import get_current_user_id
from api.entitlements.plan_resolver import PLANS
from api.entitlements.models import PlanId
from auth.client import get_supabase_admin
from core.database.async_utils import run_sync

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/usage", tags=["usage"])

# Lexi monthly limits (mirrored from lexi.py to avoid circular import)
_LEXI_MONTHLY_LIMITS: dict[PlanId, Optional[int]] = {
    PlanId.FREE:             30,  # CP2 free-for-all (keep in sync with lexi.py LEXI_MONTHLY_LIMITS)
    PlanId.STUDENT:          50,
    PlanId.PROFESSIONAL:     500,
    PlanId.POWER:            750,
    PlanId.POWER_UNLIMITED:  None,
}


class UsageSummaryResponse(BaseModel):
    # Plan info
    plan_name: str = "Free"
    plan_id: str = "free"

    # Credits (Enhance feature) — remaining only, no ratio
    credits_remaining: int = 0

    # Knowledge nodes
    nodes_used: int = 0
    nodes_limit: Optional[int] = None  # None = unlimited

    # Audio storage (MB)
    audio_storage_used_mb: int = 0
    audio_storage_limit_mb: int = 200  # Free tier default

    # Lexi queries
    lexi_queries_used: int = 0
    lexi_queries_limit: Optional[int] = 0  # None = unlimited, 0 = blocked

    # Sessions
    sessions_this_month: int = 0

    # Billing cycle
    period_reset_date: Optional[str] = None  # ISO date


def _resolve_plan(supabase, user_id: UUID) -> tuple[PlanId, Optional[str]]:
    """Resolve PlanId and period end from users table (single source of truth).

    Both confirm-purchase and RevenueCat webhook update users.plan_id,
    so this is the most reliable source. The legacy subscriptions table
    uses internal user IDs and is not updated by either flow.
    """
    try:
        resp = (
            supabase.table("users")
            .select("plan_id, subscription_expires_at")
            .eq("supabase_user_id", str(user_id))
            .maybe_single()
            .execute()
        )
        if resp and resp.data:
            mapping = {
                "free": PlanId.FREE,
                "student_pro": PlanId.STUDENT,
                "professional_pro": PlanId.PROFESSIONAL,
                "power": PlanId.POWER,
                "power_unlimited": PlanId.POWER_UNLIMITED,
            }
            plan_id = mapping.get(resp.data.get("plan_id", "free"), PlanId.FREE)
            period_end = resp.data.get("subscription_expires_at")
            return plan_id, period_end
    except Exception as exc:
        logger.warning("Could not resolve plan for user %s: %s", user_id, exc)
    return PlanId.FREE, None


@router.get("/summary", response_model=UsageSummaryResponse)
async def get_usage_summary(
    user_id: UUID = Depends(get_current_user_id),
) -> UsageSummaryResponse:
    """Return usage summary for the authenticated user."""
    supabase = get_supabase_admin()

    def _fetch():
        plan_id, period_end = _resolve_plan(supabase, user_id)
        plan = PLANS[plan_id]

        # Resolve internal user ID once (users.id vs auth.users.id)
        internal_uid = None
        audio_bytes = 0
        try:
            user_row = (
                supabase.table("users")
                .select("id, audio_storage_bytes")
                .eq("supabase_user_id", str(user_id))
                .maybe_single()
                .execute()
            )
            if user_row and user_row.data:
                internal_uid = user_row.data["id"]
                audio_bytes = user_row.data.get("audio_storage_bytes") or 0
        except Exception:
            pass

        # Credits remaining (user_profiles FK references users.id)
        credits_remaining = 0
        if internal_uid:
            try:
                up = (
                    supabase.table("user_profiles")
                    .select("transcription_credits")
                    .eq("user_id", str(internal_uid))
                    .maybe_single()
                    .execute()
                )
                if up and up.data:
                    credits_remaining = up.data.get("transcription_credits", 0) or 0
            except Exception:
                pass

        # Knowledge nodes (non-deleted) — FK references users.id (internal)
        nodes_used = 0
        if internal_uid:
            try:
                nodes = (
                    supabase.table("knowledge_nodes")
                    .select("id", count="exact")
                    .eq("user_id", str(internal_uid))
                    .eq("is_deleted", False)
                    .execute()
                )
                nodes_used = nodes.count if nodes.count is not None else 0
            except Exception:
                pass

        audio_storage_used_mb = audio_bytes // (1024 * 1024)
        audio_storage_limit_mb = int(plan.features.audio_storage_gb * 1024)

        # Lexi queries this month
        lexi_used = 0
        try:
            period = datetime.now(timezone.utc).strftime("%Y-%m")
            if internal_uid:
                lexi_resp = (
                    supabase.table("lexi_usage")
                    .select("query_count")
                    .eq("user_id", str(internal_uid))
                    .eq("period", period)
                    .maybe_single()
                    .execute()
                )
                if lexi_resp and lexi_resp.data:
                    lexi_used = lexi_resp.data.get("query_count", 0) or 0
        except Exception:
            pass

        lexi_limit = _LEXI_MONTHLY_LIMITS.get(plan_id, 0)

        # Sessions this month — FK references users.id (internal)
        sessions_this_month = 0
        if internal_uid:
            try:
                now = datetime.now(timezone.utc)
                month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()
                sess = (
                    supabase.table("sessions")
                    .select("id", count="exact")
                    .eq("user_id", str(internal_uid))
                    .gte("started_at", month_start)
                    .execute()
                )
                sessions_this_month = sess.count if sess.count is not None else 0
            except Exception:
                pass

        return UsageSummaryResponse(
            plan_name=plan.name,
            plan_id=plan_id.value,
            credits_remaining=credits_remaining,
            nodes_used=nodes_used,
            nodes_limit=plan.features.max_nodes,
            audio_storage_used_mb=audio_storage_used_mb,
            audio_storage_limit_mb=audio_storage_limit_mb,
            lexi_queries_used=lexi_used,
            lexi_queries_limit=lexi_limit,
            sessions_this_month=sessions_this_month,
            period_reset_date=period_end,
        )

    return await run_sync(_fetch)

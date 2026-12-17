"""
REST API routes for platform billing - Milestone 1 (Reworked).
"""
import hashlib
import hmac
import json
import logging
import os

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from typing import Optional
from uuid import UUID

from api.billing.platform_adapter import PlatformBillingAdapter
from api.billing.receipt_models import Platform, ReceiptVerificationRequest
from api.dependencies import get_platform_billing_adapter, get_billing_fact_consumer
from api.jobs.billing_fact_consumer import BillingFactConsumer
from auth.client import get_supabase_admin
from auth.middleware import get_current_user
from core.database.async_utils import run_sync
from postgrest.exceptions import APIError
from auth.models import AuthUser
from api.billing.credit_guard import _resolve_internal_user_id
from api.billing.credits import PLAN_CREDITS
from api.entitlements.models import PlanId

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Track 43 Phase 4: Purchase confirmation fast-path
# ---------------------------------------------------------------------------

class ConfirmPurchaseRequest(BaseModel):
    """Request body for POST /billing/confirm-purchase."""
    product_id: str  # e.g. "com.voxara.student_monthly"
    transaction_id: Optional[str] = None  # RevenueCat transaction ID for audit trail


class ConfirmPurchaseResponse(BaseModel):
    """Response from POST /billing/confirm-purchase."""
    plan_id: str
    credits: int
    message: str


router = APIRouter(prefix="/billing", tags=["platform-billing"])


class VerifyPurchaseRequest(BaseModel):
    """Request to verify a purchase receipt."""
    platform: str  # "android" or "ios"
    receipt: str   # Base64-encoded receipt data
    product_id: str  # SKU (e.g., "pro_monthly")


class VerifyPurchaseResponse(BaseModel):
    """Response after receipt verification."""
    success: bool
    facts_emitted: int
    message: str


@router.post("/verify-purchase", response_model=VerifyPurchaseResponse)
async def verify_purchase(
    request: VerifyPurchaseRequest,
    current_user: AuthUser = Depends(get_current_user),
    adapter: PlatformBillingAdapter = Depends(get_platform_billing_adapter),
    consumer: BillingFactConsumer = Depends(get_billing_fact_consumer)
):
    """
    Verify purchase receipt from mobile app.
    
    Flow:
        1. App purchases subscription via native store (Google Play / App Store)
        2. App receives purchase receipt
        3. App calls this endpoint with receipt
        4. Backend verifies receipt with platform API
        5. Backend emits BillingFacts to Slice 11
        6. Subscription state updated
    
    Args:
        request: Purchase receipt data
        current_user: Authenticated user (from JWT)
        adapter: Platform billing adapter (injected)
    
    Returns:
        Success response with facts emitted
    
    Raises:
        400: Invalid receipt
        401: User not authenticated
        500: Platform API error
    """
    try:
        # Null guard: if auth middleware resolves to None (dependency override in tests,
        # or missing bearer token path), return 401 immediately.
        if current_user is None:
            raise HTTPException(status_code=401, detail="Authentication required")

        # Get user ID from AuthUser dataclass (Track 13.8 bug #11 fix)
        # Previous code used dict-style current_user.get("sub") on a dataclass —
        # same defect class as bug #4. AuthUser.user_id is set on construction.
        user_id = current_user.user_id

        # Parse platform
        platform = Platform(request.platform.lower())
        
        # Build verification request
        verification_request = ReceiptVerificationRequest(
            platform=platform,
            receipt_data=request.receipt,
            product_id=request.product_id,
            user_id=user_id
        )
        
        # Verify and normalize
        facts = await adapter.verify_and_normalize(verification_request)
        
        # Forward facts to Slice 11 via BillingFactConsumer (Phase 4.3)
        transition_results = await consumer.consume_facts(facts)
        
        return VerifyPurchaseResponse(
            success=True,
            facts_emitted=len(facts),
            message=f"Receipt verified, {len(facts)} facts emitted, {len(transition_results)} transitions requested"
        )
    
    except ValueError as e:
        # Invalid receipt or platform
        raise HTTPException(status_code=400, detail=str(e))
    except ConnectionError as e:
        # Platform API unreachable
        raise HTTPException(status_code=500, detail=f"Platform API error: {str(e)}")


# Phase 12.0: /webhooks/stripe removed — Stripe billing decommissioned.
# All subscription events are now received via RevenueCat webhooks (Phase 12.X).


@router.post("/confirm-purchase", response_model=ConfirmPurchaseResponse)
async def confirm_purchase(
    body: ConfirmPurchaseRequest,
    current_user: AuthUser = Depends(get_current_user),
):
    """
    Track 43 Phase 4: Purchase confirmation fast-path.

    Called by the app immediately after a successful in-app purchase to
    activate the plan without waiting for the RevenueCat webhook.
    Idempotent — safe to call multiple times with the same product_id.
    """
    if current_user is None:
        raise HTTPException(status_code=401, detail="Authentication required")

    user_id = current_user.user_id
    plan_id = _product_to_plan(body.product_id)
    credits = PLAN_CREDITS.get(plan_id, PLAN_CREDITS[PlanId.FREE])

    supabase = get_supabase_admin()

    # Resolve internal user ID
    internal_id = _resolve_internal_user_id(supabase, UUID(user_id))
    if not internal_id:
        raise HTTPException(status_code=404, detail="User not found")

    def _activate():
        supabase.table("users").update({
            "subscription_state": "active",
            "plan_id": plan_id.value,
            "cancel_at_period_end": False,
        }).eq("id", str(internal_id)).execute()

        supabase.table("user_profiles").upsert({
            "user_id": str(internal_id),
            "plan_type": plan_id.value,
            "transcription_credits": credits,
        }, on_conflict="user_id").execute()

    await run_sync(_activate)

    logger.info(
        "confirm-purchase: activated user %s on plan %s (%d credits) txn=%s",
        user_id, plan_id.value, credits, body.transaction_id or "none",
    )

    return ConfirmPurchaseResponse(
        plan_id=plan_id.value,
        credits=credits,
        message=f"Plan activated: {plan_id.value}",
    )


# ---------------------------------------------------------------------------
# Product ID → PlanId mapping (Phase B: replace with RevenueCat SDK entitlements)
# ---------------------------------------------------------------------------
_PRODUCT_TO_PLAN: dict[str, PlanId] = {
    "com.voxara.student":                  PlanId.STUDENT,
    "com.voxara.student_monthly":          PlanId.STUDENT,
    "com.voxara.professional":             PlanId.PROFESSIONAL,
    "com.voxara.professional_monthly":     PlanId.PROFESSIONAL,
    "com.voxara.power":                    PlanId.POWER,
    "com.voxara.power_monthly":            PlanId.POWER,
    "com.voxara.power_unlimited":          PlanId.POWER_UNLIMITED,
    "com.voxara.power_unlimited_monthly":  PlanId.POWER_UNLIMITED,
    "com.voxara.power_unlimited_monthly_v2": PlanId.POWER_UNLIMITED,
}


def _product_to_plan(product_id: str) -> PlanId:
    return _PRODUCT_TO_PLAN.get(product_id, PlanId.PROFESSIONAL)


# ---------------------------------------------------------------------------
# RevenueCat webhook router
# ---------------------------------------------------------------------------
revenuecat_router = APIRouter(prefix="/webhooks", tags=["Webhooks"])


@revenuecat_router.post("/revenuecat")
async def revenuecat_webhook(request: Request):
    """
    RevenueCat server-to-server webhook (Track 12.X Phase A + Track 44).

    Security:    Bearer token via Authorization header.
    Idempotency: event_id checked against webhook_events table.

    Handled event types (Track 44 lifecycle):
        INITIAL_PURCHASE / RENEWAL  → activate plan + refill credits + clear cancel flags
        CANCELLATION                → set cancel_at_period_end (keep access until expiry)
        EXPIRATION                  → downgrade to free + reset credits
        PRODUCT_CHANGE              → activate new plan + refill credits + clear cancel flags
        UNCANCELLATION              → clear cancel_at_period_end flag
        BILLING_ISSUE               → log warning only (grace period — no downgrade)
        All others                  → log info + return 200
    """
    secret = os.getenv("REVENUECAT_WEBHOOK_SECRET", "")
    if not secret:
        logger.error("REVENUECAT_WEBHOOK_SECRET not configured")
        raise HTTPException(status_code=500, detail="Webhook secret not configured")

    body_bytes = await request.body()

    # RevenueCat sends the webhook authorization key as a Bearer token
    # in the Authorization header (not HMAC-SHA256).
    auth_header = request.headers.get("Authorization", "")
    expected_token = f"Bearer {secret}"
    if not hmac.compare_digest(auth_header, expected_token):
        raise HTTPException(status_code=403, detail="Invalid authorization")

    try:
        body = json.loads(body_bytes)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    event = body.get("event", {})
    event_id = event.get("id", "")
    event_type = event.get("type", "")
    user_id = event.get("app_user_id", "")

    supabase = get_supabase_admin()

    # Idempotency: skip if already processed
    existing = await run_sync(
        lambda: supabase.table("webhook_events").select("id").eq("event_id", event_id).execute()
    )
    if existing.data:
        return {"status": "already_processed"}

    # Parse expiration_at from event (RevenueCat sends ISO-8601 string)
    expiration_at = event.get("expiration_at_ms")
    expires_iso = None
    if expiration_at:
        from datetime import datetime, timezone
        expires_iso = datetime.fromtimestamp(
            expiration_at / 1000, tz=timezone.utc
        ).isoformat()

    # Event dispatch — all DB writes run in thread pool (Track 44)
    def _process_event():
        if event_type in ("INITIAL_PURCHASE", "RENEWAL"):
            plan_id = _product_to_plan(event.get("product_id", ""))
            credits = PLAN_CREDITS.get(plan_id, PLAN_CREDITS[PlanId.FREE])
            update_payload = {
                "subscription_state": "active",
                "plan_id": plan_id.value,
                "cancel_at_period_end": False,
            }
            if expires_iso:
                update_payload["subscription_expires_at"] = expires_iso
            supabase.table("users").update(update_payload).eq("supabase_user_id", user_id).execute()
            supabase.table("user_profiles").update({
                "transcription_credits": credits,
            }).eq("user_id", user_id).execute()
            logger.info(
                "RevenueCat %s: activated user %s on plan %s (%d credits)",
                event_type, user_id, plan_id.value, credits,
            )

        elif event_type == "CANCELLATION":
            # User initiated cancel — keep access until period ends (Track 44)
            update_payload = {
                "cancel_at_period_end": True,
            }
            if expires_iso:
                update_payload["subscription_expires_at"] = expires_iso
            supabase.table("users").update(update_payload).eq("supabase_user_id", user_id).execute()
            logger.info(
                "RevenueCat CANCELLATION: user %s cancel_at_period_end=true (expires %s)",
                user_id, expires_iso or "unknown",
            )

        elif event_type == "EXPIRATION":
            # Period actually ended — downgrade to free now
            supabase.table("users").update({
                "subscription_state": "free",
                "plan_id": PlanId.FREE.value,
                "cancel_at_period_end": False,
                "subscription_expires_at": None,
            }).eq("supabase_user_id", user_id).execute()
            supabase.table("user_profiles").update({
                "transcription_credits": PLAN_CREDITS[PlanId.FREE],
            }).eq("user_id", user_id).execute()
            logger.info("RevenueCat EXPIRATION: downgraded user %s to free", user_id)

        elif event_type == "PRODUCT_CHANGE":
            # Plan upgrade/downgrade — activate new plan immediately (C2: clear cancel flags)
            new_product = event.get("new_product_id", "") or event.get("product_id", "")
            plan_id = _product_to_plan(new_product)
            credits = PLAN_CREDITS.get(plan_id, PLAN_CREDITS[PlanId.FREE])
            update_payload = {
                "subscription_state": "active",
                "plan_id": plan_id.value,
                "cancel_at_period_end": False,
            }
            if expires_iso:
                update_payload["subscription_expires_at"] = expires_iso
            supabase.table("users").update(update_payload).eq("supabase_user_id", user_id).execute()
            supabase.table("user_profiles").update({
                "transcription_credits": credits,
            }).eq("user_id", user_id).execute()
            logger.info(
                "RevenueCat PRODUCT_CHANGE: user %s → plan %s (%d credits)",
                user_id, plan_id.value, credits,
            )

        elif event_type == "UNCANCELLATION":
            # User re-subscribed before period ended — clear cancel flags
            supabase.table("users").update({
                "cancel_at_period_end": False,
            }).eq("supabase_user_id", user_id).execute()
            logger.info("RevenueCat UNCANCELLATION: user %s reactivated", user_id)

        elif event_type == "BILLING_ISSUE":
            logger.warning(
                "RevenueCat BILLING_ISSUE for user %s — grace period active, no downgrade yet",
                user_id,
            )
        else:
            logger.info(
                "RevenueCat event %s (type=%s) — no action taken", event_id, event_type
            )
        # Insert idempotency record (after processing)
        try:
            supabase.table("webhook_events").insert({
                "event_id": event_id,
                "event_type": event_type,
                "user_id": user_id or None,
            }).execute()
        except APIError as e:
            if getattr(e, "code", None) == "23503":
                logger.warning(
                    "webhook_events FK violation for user_id=%s; logging with user_id=None",
                    user_id,
                )
                supabase.table("webhook_events").insert({
                    "event_id": event_id,
                    "event_type": event_type,
                    "user_id": None,
                }).execute()
            else:
                raise

    await run_sync(_process_event)
    return {"status": "ok"}

"""
REST API routes for billing - Milestone 1.
"""
from uuid import UUID
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from typing import Annotated

from api.billing.service import BillingService
from auth.middleware import get_current_user
from auth.models import AuthUser
from api.dependencies import get_billing_service


router = APIRouter(prefix="/billing", tags=["billing"])


# Phase 12.0: create-checkout-session (Stripe) removed.
# Subscriptions are now handled via /billing/verify-purchase (RevenueCat).


class BillingStatusResponse(BaseModel):
    """Billing status response."""
    state: str
    credits_remaining: int
    grace_cycles: int
    last_refill_date: str | None



@router.get("/status", response_model=BillingStatusResponse)
async def get_billing_status(
    current_user: AuthUser = Depends(get_current_user),
    billing_service: BillingService = Depends(get_billing_service),
):
    """Get user billing status."""
    user_id = UUID(current_user.user_id)
    
    status = billing_service.get_billing_status(user_id)
    
    # Handle partial dicts (e.g. the "no billing state" fallback path which
    # returns only state + credits_remaining without grace_cycles).
    return BillingStatusResponse(
        state=status.get("state", "unknown"),
        credits_remaining=status.get("credits_remaining", 0),
        grace_cycles=status.get("grace_cycles", 0),
        last_refill_date=status.get("last_refill_date"),
    )


@router.get("/credits")
async def get_credits(
    current_user: AuthUser = Depends(get_current_user),
    billing_service: BillingService = Depends(get_billing_service),
):
    """Get user credits remaining."""
    user_id = UUID(current_user.user_id)
    
    status = billing_service.get_billing_status(user_id)
    
    return {
        "credits_remaining": status.get("credits_remaining", 0),
    }

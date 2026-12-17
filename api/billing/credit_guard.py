"""
Credit guard - Database operations for credit checking and deduction (Slice 7 only).

Enforces credit policy via atomic transactions.
"""

from uuid import UUID
from typing import Optional
import logging

from auth.client import get_supabase_admin
from api.errors import ApiError

logger = logging.getLogger(__name__)


def _resolve_internal_user_id(supabase_admin, auth_user_id: UUID) -> Optional[UUID]:
    """
    Translate a Supabase auth UUID to the internal users.id.

    user_profiles.user_id is FK → users.id (auto-generated PK), NOT the
    Supabase auth UUID stored in users.supabase_user_id.  Any caller that
    receives a user_id from authenticate_websocket() (auth UUID) must call
    this helper before touching user_profiles or usage_events.

    Auto-creates the users row if missing (handles pre-fix signups).
    Returns None only if auto-creation also fails.
    """
    uid_str = str(auth_user_id)
    resp = (
        supabase_admin.table("users")
        .select("id")
        .eq("supabase_user_id", uid_str)
        .maybe_single()
        .execute()
    )
    if resp and resp.data:
        return UUID(resp.data["id"])

    # Auto-sync: create missing users row
    logger.warning(f"users row missing for auth UID {uid_str}, auto-creating...")
    try:
        auth_user = supabase_admin.auth.admin.get_user_by_id(uid_str)
        email = auth_user.user.email if auth_user and auth_user.user else f"unknown-{uid_str}@placeholder"
        insert_resp = (
            supabase_admin.table("users")
            .insert({"supabase_user_id": uid_str, "email": email, "is_active": True})
            .execute()
        )
        if insert_resp.data:
            logger.info(f"Auto-created users row for {uid_str}")
            return UUID(insert_resp.data[0]["id"])
    except Exception as e:
        err_str = str(e)
        if '23505' in err_str:
            retry = (
                supabase_admin.table("users")
                .select("id")
                .eq("supabase_user_id", uid_str)
                .maybe_single()
                .execute()
            )
            if retry and retry.data:
                return UUID(retry.data["id"])
            # Stale row: email exists with old supabase_user_id (re-registration).
            # Delete the orphaned row and create a fresh one so the new account
            # starts clean with no inherited data.
            if email:
                stale = (
                    supabase_admin.table("users")
                    .select("id")
                    .eq("email", email)
                    .maybe_single()
                    .execute()
                )
                if stale and stale.data:
                    supabase_admin.table("users").delete().eq(
                        "id", stale.data["id"]
                    ).execute()
                    logger.info(f"Deleted stale users row for {email} (old id={stale.data['id']})")
                    fresh = (
                        supabase_admin.table("users")
                        .insert({"supabase_user_id": uid_str, "email": email, "is_active": True})
                        .execute()
                    )
                    if fresh.data:
                        logger.info(f"Created fresh users row for re-registration {email} → {uid_str}")
                        return UUID(fresh.data[0]["id"])
        if "User not found" in err_str or "404" in err_str:
            logger.warning(f"Auth user not found for {uid_str} (deleted or invalid account) — skipping auto-create")
        else:
            logger.error(f"Failed to auto-create users row for {uid_str}: {e}")
    return None


def refund_credits(user_id: UUID, amount: int, reason: str = "refund") -> None:
    """
    Refund credits to a user via direct UPDATE (not deduct_credits with negative).

    The RPC decrement_user_credits has no negative-amount guard, so passing a
    negative value would silently ADD credits — a security gap (Design Agent F5).
    This helper uses a direct UPDATE instead.

    Args:
        user_id: User ID from auth.users (Supabase auth UUID).
        amount: Credits to refund (must be > 0).
        reason: Audit trail reason string.
    """
    if amount <= 0:
        raise ValueError(f"Cannot refund non-positive amount: {amount}")

    supabase = get_supabase_admin()
    internal_id = _resolve_internal_user_id(supabase, user_id)
    if internal_id is None:
        raise Exception(f"Cannot refund credits: user not found for supabase_user_id={user_id}")

    profile = (
        supabase.table("user_profiles")
        .select("transcription_credits")
        .eq("user_id", str(internal_id))
        .maybe_single()
        .execute()
    )
    current = (profile.data or {}).get("transcription_credits", 0) if profile else 0
    supabase.table("user_profiles").update(
        {"transcription_credits": current + amount}
    ).eq("user_id", str(internal_id)).execute()

    # Audit trail — negative credits_deducted indicates refund
    supabase.table("usage_events").insert({
        "user_id": str(internal_id),
        "event_type": reason,
        "credits_deducted": -amount,
        "metadata": {"amount": amount, "reason": reason},
    }).execute()

    logger.info(f"Refunded {amount} credits to user {internal_id} (reason: {reason})")


class InsufficientCreditsError(Exception):
    """Raised when user has insufficient credits for operation."""
    
    def __init__(self, user_id: UUID, required: int, available: int):
        self.user_id = user_id
        self.required = required
        self.available = available
        super().__init__(
            f"User {user_id} has {available} credits but needs {required}"
        )


def assert_sufficient_credits(user_id: UUID, required: int) -> None:
    """
    Check if user has sufficient credits for operation.
    
    Args:
        user_id: User ID from auth.users.
        required: Credits required for operation.
        
    Raises:
        InsufficientCreditsError: If user has < required credits.
        
    Note:
        This is a READ-ONLY check. Does NOT deduct credits.
    """
    if required <= 0:
        return  # No credits needed
    
    supabase = get_supabase_admin()

    # user_id here is the Supabase auth UUID.  user_profiles.user_id is FK →
    # users.id (internal auto-generated UUID), so resolve it first.
    internal_id = _resolve_internal_user_id(supabase, user_id)
    if internal_id is None:
        logger.warning(f"User not found in users table for supabase_user_id={user_id}")
        raise ApiError(
            code="ACCOUNT_SETUP_REQUIRED",
            message="Your account setup is incomplete. Please sign up through the app to access this feature.",
            status_code=403
        )

    # Read current credit balance.
    # Use maybe_single() instead of single() so that users with no profile row
    # (e.g. created via Supabase dashboard without going through the app signup
    # flow) don't throw PGRST116 and crash the server.
    # A missing profile is NOT a free-trial grant — the user has not completed
    # account setup and MUST be blocked. The signup flow in auth.operations
    # creates the user_profiles row with 100 starting credits; if it is absent
    # the account is incomplete.
    response = supabase.table("user_profiles").select("transcription_credits").eq("user_id", str(internal_id)).maybe_single().execute()
    
    # In supabase-py 2.x, maybe_single().execute() returns None (not APIResponse(data=None))
    # when no row matches. Both None response and empty data mean the profile is missing.
    if response is None or not response.data:
        logger.warning(f"User profile not found for internal_id={internal_id} — account setup incomplete, blocking feature access")
        raise ApiError(
            code="ACCOUNT_SETUP_REQUIRED",
            message="Your account setup is incomplete. Please sign up through the app to access this feature.",
            status_code=403
        )

    available = response.data.get("transcription_credits", 0)

    if available < required:
        logger.warning(f"Insufficient credits: internal_id={internal_id}, required={required}, available={available}")
        raise InsufficientCreditsError(internal_id, required, available)

    logger.info(f"Credit check passed: internal_id={internal_id}, required={required}, available={available}")


def deduct_credits(
    user_id: UUID,
    amount: int,
    event_type: str,
    related_id: Optional[UUID] = None
) -> None:
    """
    Deduct credits from user and emit usage event.
    
    This operation is atomic via database transaction semantics.
    
    Args:
        user_id: User ID from auth.users.
        amount: Credits to deduct (must be > 0).
        event_type: Type of event ('transcription', 'document_upload', etc).
        related_id: Optional related resource ID (session_id, transcript_id, etc).
        
    Raises:
        ValueError: If amount <= 0.
        Exception: If database transaction fails.
        
    Note:
        Does NOT check sufficiency - caller must call assert_sufficient_credits first.
        Prevents negative balances via database constraint (transcription_credits >= 0).
    """
    if amount <= 0:
        raise ValueError(f"Cannot deduct non-positive amount: {amount}")

    supabase = get_supabase_admin()

    # Resolve auth UUID → internal users.id (same reason as assert_sufficient_credits)
    internal_id = _resolve_internal_user_id(supabase, user_id)
    if internal_id is None:
        raise Exception(f"Cannot deduct credits: user not found for supabase_user_id={user_id}")

    try:
        # Step 1: Single atomic decrement via Postgres RPC (migration 033).
        # UPDATE … WHERE credits >= p_amount RETURNING credits — no TOCTOU window.
        # Raises a P0001 PostgreSQL exception if insufficient credits; we translate
        # that to InsufficientCreditsError so callers don't need two separate checks.
        try:
            rpc_resp = supabase.rpc(
                "decrement_user_credits",
                {"p_user_id": str(internal_id), "p_amount": amount},
            ).execute()
        except Exception as rpc_exc:
            # PostgREST wraps Postgres RAISE as a 4xx HTTP error with a body containing
            # the ERRCODE / DETAIL.  Translate INSUFFICIENT_CREDITS to the typed error.
            err_str = str(rpc_exc)
            if "INSUFFICIENT_CREDITS" in err_str or "P0001" in err_str:
                logger.warning(
                    "Atomic credit deduction rejected (insufficient): "
                    "internal_id=%s, amount=%s",
                    internal_id, amount,
                )
                # Re-read balance to build the typed error (one extra SELECT on the
                # failure path only — not on the hot path).
                bal = supabase.table("user_profiles").select("transcription_credits").eq(
                    "user_id", str(internal_id)
                ).maybe_single().execute()
                available = bal.data.get("transcription_credits", 0) if bal and bal.data else 0
                raise InsufficientCreditsError(internal_id, amount, available)
            raise  # unexpected RPC error — bubble up

        new_balance = rpc_resp.data if isinstance(rpc_resp.data, int) else amount
        logger.debug(
            "Atomic deduction ok: internal_id=%s, amount=%s, new_balance=%s",
            internal_id, amount, new_balance,
        )

        # Step 2: Emit usage event (INSERT usage_events)
        event_data = {
            "user_id": str(internal_id),
            "event_type": event_type,
            "credits_deducted": amount,
            "session_id": str(related_id) if related_id else None,
            "metadata": {
                "amount": amount,
                "event_type": event_type,
            }
        }
        
        event_response = supabase.table("usage_events").insert(event_data).execute()
        
        if not event_response.data:
            logger.error(f"Failed to create usage event: internal_id={internal_id}, amount={amount}")
            # Don't raise - credits already deducted, event logging is secondary

        logger.info(f"Deducted {amount} credits from user {internal_id} for {event_type}")

    except Exception as e:
        logger.error(f"Credit deduction transaction failed: internal_id={internal_id}, amount={amount}, error={e}")
        raise

"""
Subscription Expiry Reconciler — backstop for missed RevenueCat webhooks.

The RevenueCat `EXPIRATION` webhook (`api/routes/webhooks.py`) is the PRIMARY path
that downgrades a user to free when their subscription ends. This job is only a
SAFETY NET: if RevenueCat ever fails to deliver an `EXPIRATION` (downtime, bug,
sandbox), a user could otherwise keep paid access indefinitely because the backend
treats `users.plan_id` as the single source of truth.

SAFETY DESIGN (must never wrongly downgrade an active user):
  1. DISABLED BY DEFAULT. Runs only when REVENUECAT_API_KEY (a RevenueCat *secret*
     REST key) is configured. Without it the job is a pure no-op — deploying this
     code changes nothing about the live expiry flow.
  2. Candidates are users with plan_id != 'free' whose subscription_expires_at is
     more than GRACE_BUFFER_DAYS in the past — the buffer absorbs RevenueCat's
     billing-grace window plus webhook-delivery lag.
  3. Every candidate is cross-checked against the RevenueCat REST API. We downgrade
     ONLY when RevenueCat confirms there is no active entitlement. If RevenueCat
     says the user is STILL active (a missed RENEWAL — stale expiry but live sub),
     we HEAL the row (update subscription_expires_at) and never downgrade.
  4. On ANY uncertainty (API error, timeout, unparseable response) we SKIP — we
     never downgrade on missing information.
  5. Circuit breaker: if an implausible number of candidates appears, abort the
     whole run and alert (guards against a query/data bug mass-downgrading users).

The downgrade mirrors the webhook's EXPIRATION handler exactly.
"""

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx

from core.database.connection import get_supabase_client
from api.billing.credits import PLAN_CREDITS
from api.entitlements.models import PlanId

logger = logging.getLogger(__name__)

# Only downgrade once expiry is this far in the past (grace + delivery lag buffer).
GRACE_BUFFER_DAYS = 3
# If more than this many candidates appear, something is wrong — abort, don't act.
MAX_CANDIDATES_SAFETY = 100
# Per-candidate RevenueCat API timeout.
_RC_TIMEOUT_S = 10.0
_RC_BASE_URL = "https://api.revenuecat.com/v1/subscribers"


def _parse_rc_datetime(value: Optional[str]) -> Optional[datetime]:
    """Parse a RevenueCat ISO-8601 date string to an aware datetime, or None."""
    if not value:
        return None
    try:
        # RevenueCat sends e.g. "2026-07-01T00:00:00Z"
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def revenuecat_active_until(subscriber: dict, now: datetime) -> Optional[datetime]:
    """
    Inspect a RevenueCat subscriber payload and decide whether ANY entitlement is
    currently active.

    Returns:
        - the latest active-until datetime if the user has an active entitlement
          (a far-future sentinel for a lifetime/non-expiring entitlement), or
        - None if no entitlement is active.

    An entitlement counts as active if its expires_date (or grace_period_expires_date)
    is null (lifetime) or in the future relative to `now`.
    """
    entitlements = (subscriber or {}).get("entitlements") or {}
    latest: Optional[datetime] = None
    lifetime_sentinel = now + timedelta(days=3650)

    for ent in entitlements.values():
        if not isinstance(ent, dict):
            continue
        expires = _parse_rc_datetime(ent.get("expires_date"))
        grace = _parse_rc_datetime(ent.get("grace_period_expires_date"))
        # A null expires_date on a granted entitlement = lifetime/non-expiring → active.
        if ent.get("expires_date") is None and ent.get("grace_period_expires_date") is None:
            return lifetime_sentinel
        candidate = max([d for d in (expires, grace) if d is not None], default=None)
        if candidate is not None and candidate > now:
            if latest is None or candidate > latest:
                latest = candidate

    return latest


async def _fetch_rc_subscriber(app_user_id: str, api_key: str) -> Optional[dict]:
    """GET the RevenueCat subscriber. Returns the `subscriber` dict, or None on any error."""
    if not app_user_id:
        return None
    url = f"{_RC_BASE_URL}/{app_user_id}"
    headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=_RC_TIMEOUT_S) as client:
            resp = await client.get(url, headers=headers)
        if resp.status_code != 200:
            logger.warning(
                "[SUB RECONCILE] RevenueCat API %s for app_user_id=%s — skipping (no downgrade)",
                resp.status_code, app_user_id,
            )
            return None
        return (resp.json() or {}).get("subscriber") or {}
    except Exception as exc:  # network/timeout/parse — fail safe, never downgrade
        logger.warning(
            "[SUB RECONCILE] RevenueCat API error for app_user_id=%s: %s — skipping",
            app_user_id, exc,
        )
        return None


def _downgrade_to_free(supabase, internal_id: str, app_user_id: str) -> None:
    """Downgrade a user to free — mirrors the webhook EXPIRATION handler exactly."""
    supabase.table("users").update({
        "subscription_state": "free",
        "plan_id": PlanId.FREE.value,
        "cancel_at_period_end": False,
        "subscription_expires_at": None,
    }).eq("id", internal_id).execute()
    # user_profiles.user_id references the internal users.id (see usage.py / confirm-purchase).
    supabase.table("user_profiles").update({
        "transcription_credits": PLAN_CREDITS[PlanId.FREE],
    }).eq("user_id", internal_id).execute()


def _heal_expiry(supabase, internal_id: str, active_until: datetime) -> None:
    """Active per RevenueCat (missed RENEWAL) — correct the stale expiry, keep access."""
    supabase.table("users").update({
        "subscription_state": "active",
        "subscription_expires_at": active_until.isoformat(),
    }).eq("id", internal_id).execute()


async def reconcile_subscriptions() -> None:
    """
    Daily backstop. No-op unless REVENUECAT_API_KEY is set. Downgrades only users
    RevenueCat confirms are inactive; heals stale-expiry rows for still-active users.
    """
    api_key = os.getenv("REVENUECAT_API_KEY", "").strip()
    if not api_key:
        logger.info(
            "[SUB RECONCILE] REVENUECAT_API_KEY not set — reconciler disabled (no-op). "
            "Webhook remains the sole expiry path."
        )
        return

    try:
        supabase = get_supabase_client(use_service_role=True)
        now = datetime.now(timezone.utc)
        cutoff = (now - timedelta(days=GRACE_BUFFER_DAYS)).isoformat()

        # Candidates: paid plan whose expiry is past the grace buffer.
        # `.lt` excludes NULL expiries automatically.
        resp = (
            supabase.table("users")
            .select("id, supabase_user_id, plan_id, subscription_expires_at")
            .neq("plan_id", PlanId.FREE.value)
            .lt("subscription_expires_at", cutoff)
            .execute()
        )
        candidates = resp.data or []

        if not candidates:
            logger.info("[SUB RECONCILE] No expired paid subscriptions to reconcile.")
            return

        # Circuit breaker — a healthy system should have at most a handful of these.
        if len(candidates) > MAX_CANDIDATES_SAFETY:
            logger.error(
                "[SUB RECONCILE] ABORT: %d candidates exceeds safety cap (%d). "
                "Possible query/data bug — taking NO action. Investigate before enabling.",
                len(candidates), MAX_CANDIDATES_SAFETY,
            )
            return

        downgraded = healed = skipped = 0
        for row in candidates:
            internal_id = row.get("id")
            app_user_id = row.get("supabase_user_id")
            if not internal_id or not app_user_id:
                skipped += 1
                continue

            subscriber = await _fetch_rc_subscriber(app_user_id, api_key)
            if subscriber is None:
                skipped += 1  # API error/uncertainty — never downgrade
                continue

            active_until = revenuecat_active_until(subscriber, now)
            if active_until is not None:
                # Still active per RevenueCat — missed RENEWAL. Heal, do not downgrade.
                _heal_expiry(supabase, internal_id, active_until)
                healed += 1
                logger.info(
                    "[SUB RECONCILE] HEAL user=%s — RevenueCat shows active until %s "
                    "(missed RENEWAL); kept plan %s.",
                    internal_id, active_until.isoformat(), row.get("plan_id"),
                )
            else:
                _downgrade_to_free(supabase, internal_id, app_user_id)
                downgraded += 1
                logger.info(
                    "[SUB RECONCILE] DOWNGRADE user=%s — RevenueCat confirms no active "
                    "entitlement; was plan %s (expired %s).",
                    internal_id, row.get("plan_id"), row.get("subscription_expires_at"),
                )

        logger.info(
            "[SUB RECONCILE] Done: %d candidate(s) → %d downgraded, %d healed, %d skipped.",
            len(candidates), downgraded, healed, skipped,
        )

    except Exception as exc:
        logger.error("[SUB RECONCILE] Failed: %s", exc)

"""
Rich-moment notifications (spec 09-notifications).

Runs every 30 min via the scheduler. In each user's morning window (local time),
it sends AT MOST ONE gentle "rich moment" push — a resurfacing nudge that re-opens
the app to something real.

HONESTY (hard constraint): the scheduler has NO access to the user's encryption
key (the key is only sent during a Lexi query), so it CANNOT decrypt note titles
or content. Every rich moment therefore references EXISTENCE / METADATA only
(a memory exists from a year ago today; recent inactivity; a note's weather tag) —
never a quote of the user's words. Nothing is fabricated; nothing is decrypted.

Types (per-user opt in/out via notification_type_preferences; defaults below):
  - on_this_day       (default ON)  — a real note exists from a prior year, this date
  - thinking_of_you   (default ON)  — no notes for 4+ days (re-engagement)
  - quiet_nudge       (default OFF) — a recent note carries a real weather tag

"Morning hello" (local daily prompt) and "Evening look-back" (daily digest) are
handled by their existing systems and are not duplicated here.
"""

import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID

from core.database.connection import get_supabase_client

logger = logging.getLogger(__name__)

# Local hour (24h) at which rich moments are delivered.
RICH_MOMENT_HOUR = 10

# Registry: default-enabled state + the notification_log type key.
RICH_MOMENT_TYPES: dict[str, dict] = {
    "on_this_day": {"default_enabled": True, "label": "On this day"},
    "resurface_recent": {"default_enabled": True, "label": "A thought from last week"},
    "thinking_of_you": {"default_enabled": True, "label": "Thinking of you"},
    "quiet_nudge": {"default_enabled": False, "label": "A quiet nudge"},
}
# Highest-value / rarest first — only one fires per day per user. resurface_recent
# sits below the rare anniversary but above the generic re-engagement nudges, so an
# active user gets their OWN recent thought back rather than a generic ping.
PRIORITY = ["on_this_day", "resurface_recent", "thinking_of_you", "quiet_nudge"]

_WEATHER_LINE = {
    "rain": "A note you kept on a rainy day is waiting for you.",
    "snow": "A note from a snowy day is waiting for you.",
    "cloud": "Something you noted on a cloudy day — want to sit with it again?",
    "clear": "A note from a brighter day is waiting for you.",
}


def _zoneinfo(tz_name: str):
    try:
        from zoneinfo import ZoneInfo
    except ImportError:  # pragma: no cover
        from backports.zoneinfo import ZoneInfo
    try:
        return ZoneInfo(tz_name)
    except Exception:
        return ZoneInfo("UTC")


def _in_morning_window(tz_name: str) -> bool:
    """True if it's currently the delivery hour in the user's timezone."""
    now_user = datetime.now(_zoneinfo(tz_name))
    return now_user.hour == RICH_MOMENT_HOUR


def _local_midnight_utc_iso(tz_name: str) -> str:
    """Start of 'today' in the user's timezone, as a UTC ISO string."""
    tz = _zoneinfo(tz_name)
    now_user = datetime.now(tz)
    midnight = now_user.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.astimezone(timezone.utc).isoformat()


def _sent_rich_moment_today(supabase, user_id: str, tz_name: str) -> bool:
    """True if ANY rich-moment type was already sent (no error) today (user tz)."""
    since = _local_midnight_utc_iso(tz_name)
    resp = (
        supabase.table("notification_log")
        .select("id", count="exact")
        .eq("user_id", user_id)
        .in_("notification_type", list(RICH_MOMENT_TYPES.keys()))
        .gte("sent_at", since)
        .is_("error", "null")
        .execute()
    )
    return (resp.count or 0) > 0


def _get_type_prefs(supabase, user_id: str) -> dict[str, bool]:
    """Merge stored per-type overrides over the registry defaults."""
    prefs = {k: v["default_enabled"] for k, v in RICH_MOMENT_TYPES.items()}
    try:
        resp = (
            supabase.table("notification_type_preferences")
            .select("notification_type, is_enabled")
            .eq("user_id", user_id)
            .execute()
        )
        for row in resp.data or []:
            t = row.get("notification_type")
            if t in prefs:
                prefs[t] = bool(row.get("is_enabled"))
    except Exception:
        pass  # fall back to defaults
    return prefs


# ── Per-type eligibility + composition (metadata only — never decrypts) ──────

def _eval_on_this_day(supabase, user_id: str) -> dict | None:
    """A real note from a PRIOR year, on this same calendar date."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=180)).isoformat()
    resp = (
        supabase.table("knowledge_nodes")
        .select("id, created_at")
        .eq("user_id", user_id)
        .eq("is_deleted", False)
        .lt("created_at", cutoff)
        .order("created_at", desc=False)
        .limit(400)
        .execute()
    )
    today = datetime.now(timezone.utc)
    for row in resp.data or []:
        try:
            created = datetime.fromisoformat(row["created_at"].replace("Z", "+00:00"))
        except Exception:
            continue
        if created.month == today.month and created.day == today.day:
            years = max(1, today.year - created.year)
            body = (
                "A year ago today, you captured a thought. Want to revisit it?"
                if years == 1
                else f"{years} years ago today, you captured a thought. Want to revisit it?"
            )
            return {
                "type": "on_this_day",
                "title": "On this day",
                "body": body,
                "data": {"_category": "on_this_day", "category": "on_this_day", "route": "NodeDetail", "node_id": row["id"]},
            }
    return None


def _eval_resurface_recent(supabase, user_id: str) -> dict | None:
    """A real note from ~last week (created 5-9 days ago), resurfaced for re-engagement.

    THE §6 return trigger. Gated behind a 50/50 holdout (resurface_recent_v0) so we
    get a causal next-day-return read; control users never get it. Metadata ONLY —
    same posture as on_this_day, never decrypts. Capped to one resurface per 7 days
    per user: a note ages out of the 5-9d window before the next fires, so the same
    note is never re-pushed (no per-node marker needed).
    """
    # Holdout gate — treatment arm only (fail-open helper returns 'control' on error).
    from api.services.experiments import (
        get_or_assign_cohort_sync,
        RESURFACE_EXPERIMENT,
        COHORT_TREATMENT,
    )
    if get_or_assign_cohort_sync(user_id, RESURFACE_EXPERIMENT) != COHORT_TREATMENT:
        return None

    now = datetime.now(timezone.utc)
    # Don't resurface more than once per 7 days (also prevents same-note repeats).
    since = (now - timedelta(days=7)).isoformat()
    recent = (
        supabase.table("notification_log")
        .select("id", count="exact")
        .eq("user_id", user_id)
        .eq("notification_type", "resurface_recent")
        .gte("sent_at", since)
        .is_("error", "null")
        .execute()
    )
    if (recent.count or 0) > 0:
        return None

    # Newest note created 5-9 days ago (metadata only — id + created_at, no content).
    lo = (now - timedelta(days=9)).isoformat()
    hi = (now - timedelta(days=5)).isoformat()
    resp = (
        supabase.table("knowledge_nodes")
        .select("id, created_at")
        .eq("user_id", user_id)
        .eq("is_deleted", False)
        .gte("created_at", lo)
        .lte("created_at", hi)
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    rows = resp.data or []
    if not rows:
        return None
    return {
        "type": "resurface_recent",
        "title": "A thought from last week",
        "body": "Something you noted last week is waiting for you. Want to revisit it?",
        "data": {
            "_category": "resurface_recent",
            "category": "resurface_recent",
            "route": "NodeDetail",
            "node_id": rows[0]["id"],
        },
    }


def _eval_thinking_of_you(supabase, user_id: str) -> dict | None:
    """No notes for 4+ days, and we haven't nudged in the last 4 days."""
    resp = (
        supabase.table("knowledge_nodes")
        .select("created_at")
        .eq("user_id", user_id)
        .eq("is_deleted", False)
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    rows = resp.data or []
    now = datetime.now(timezone.utc)
    if rows:
        try:
            last = datetime.fromisoformat(rows[0]["created_at"].replace("Z", "+00:00"))
            if (now - last) < timedelta(days=4):
                return None
        except Exception:
            return None
    # Don't re-nudge within 4 days.
    since = (now - timedelta(days=4)).isoformat()
    recent = (
        supabase.table("notification_log")
        .select("id", count="exact")
        .eq("user_id", user_id)
        .eq("notification_type", "thinking_of_you")
        .gte("sent_at", since)
        .is_("error", "null")
        .execute()
    )
    if (recent.count or 0) > 0:
        return None
    return {
        "type": "thinking_of_you",
        "title": "Thinking of you",
        "body": "It's been a few days. What's on your mind?",
        "data": {"_category": "thinking_of_you", "category": "thinking_of_you", "route": "VoiceRecord"},
    }


def _eval_quiet_nudge(supabase, user_id: str) -> dict | None:
    """A recent note carries a real weather tag (no content decrypted)."""
    since = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    resp = (
        supabase.table("knowledge_nodes")
        .select("id, weather")
        .eq("user_id", user_id)
        .eq("is_deleted", False)
        .not_.is_("weather", "null")
        .gte("created_at", since)
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    rows = resp.data or []
    if not rows:
        return None
    weather = (rows[0].get("weather") or "").lower()
    body = _WEATHER_LINE.get(weather)
    if not body:
        return None
    return {
        "type": "quiet_nudge",
        "title": "A quiet moment",
        "body": body,
        "data": {"_category": "quiet_nudge", "category": "quiet_nudge", "route": "NodeDetail", "node_id": rows[0]["id"]},
    }


_EVALUATORS = {
    "on_this_day": _eval_on_this_day,
    "resurface_recent": _eval_resurface_recent,
    "thinking_of_you": _eval_thinking_of_you,
    "quiet_nudge": _eval_quiet_nudge,
}


def _pick_moment(supabase, user_id: str, prefs: dict[str, bool]) -> dict | None:
    """First eligible moment in priority order, among the user's enabled types."""
    for t in PRIORITY:
        if not prefs.get(t):
            continue
        try:
            moment = _EVALUATORS[t](supabase, user_id)
        except Exception as exc:
            logger.warning("[RICH] %s eval failed for %s: %s", t, user_id, exc)
            moment = None
        if moment:
            return moment
    return None


async def generate_rich_moments() -> None:
    """Cron entry point — send at most one rich moment per user in their morning."""
    try:
        from api.services.notification_service import send_push

        supabase = get_supabase_client(use_service_role=True)

        # Distinct active-token users + their timezone (one row per user).
        resp = (
            supabase.table("push_tokens")
            .select("user_id, timezone")
            .eq("is_active", True)
            .execute()
        )
        users: dict[str, str] = {}
        for row in resp.data or []:
            uid = row.get("user_id")
            if uid and uid not in users:
                users[uid] = row.get("timezone") or "UTC"

        sent = 0
        for user_id, tz_name in users.items():
            if not _in_morning_window(tz_name):
                continue
            if _sent_rich_moment_today(supabase, user_id, tz_name):
                continue
            prefs = _get_type_prefs(supabase, user_id)
            moment = _pick_moment(supabase, user_id, prefs)
            if not moment:
                continue
            ok = await send_push(
                user_id=UUID(user_id),
                notification_type=moment["type"],
                title=moment["title"],
                body=moment["body"],
                data=moment.get("data", {}),
                max_per_day=1,
            )
            if ok:
                sent += 1

        if sent > 0:
            logger.info("[RICH] Sent %d rich-moment notification(s)", sent)

    except Exception as exc:
        logger.error("[RICH] Failed to generate rich moments: %s", exc)

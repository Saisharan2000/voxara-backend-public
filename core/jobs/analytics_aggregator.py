"""
Analytics Aggregator Job

Daily cron job to aggregate analytics metrics for the founder dashboard.
Runs at 12:05 AM UTC daily to create snapshots in analytics_daily_snapshots table.

Part of Track 10: Founder Analytics Dashboard - Phase 10.1
"""

import logging
from datetime import date, timedelta
from typing import Dict, Any, List, Optional
from decimal import Decimal

from core.database.connection import get_supabase_client

logger = logging.getLogger(__name__)

# A/B experiment whose retention we split by arm (STEP 3b). The follow-up engine
# 50/50 holdout: treatment=engine, control=legacy one-shot reflect. Splitting
# active-users / D1 / D7 by arm measures the engine's incremental lift.
FOLLOWUP_ENGINE_EXPERIMENT = "followup_engine_v0"
# §6 resurfacing D2 holdout (rich_moments 'resurface_recent'): treatment gets the push,
# control is held out → the resurface_recent_v0 d2_rate delta is the causal return lift.
RESURFACE_EXPERIMENT = "resurface_recent_v0"
EXPERIMENT_COHORTS = ("treatment", "control")


def _compute_cohort_breakdown(
    db,
    target_date: date,
    experiment_key: str = FOLLOWUP_ENGINE_EXPERIMENT,
) -> Dict[str, Any]:
    """Split active-users + D1 + D7 retention by A/B cohort (STEP 3b analysis).

    Additive and self-contained — joins experiment_assignments to users so the
    follow-up engine's incremental lift over the legacy holdout can be read per arm.

    Per cohort it returns:
      - assigned     : users assigned to the arm (denominator base)
      - active_7d    : assigned users with last_login_at within the last 7 days
      - d1_eligible / d1_retained : of users assigned >= 1 full day ago, how many
                       logged in on or after their assigned_at + 1 day (D1 return)
      - d7_eligible / d7_retained : same, 7-day horizon
      - d1_rate / d7_rate : retained / eligible (0.0 when eligible == 0)

    Retention is anchored on assigned_at (the user's entry into the experiment) and
    measured against last_login_at (kept fresh by migration 055's trigger). This is
    a pragmatic "did they come back" proxy on the columns we have — NOT a full
    cohort table — and is deliberately defensive: any failure returns an empty
    breakdown so it never breaks the aggregate.
    """
    breakdown: Dict[str, Any] = {"experiment_key": experiment_key, "cohorts": {}}
    try:
        seven_days_ago = (target_date - timedelta(days=7)).isoformat()

        for cohort in EXPERIMENT_COHORTS:
            # All assignments for this arm. assigned_at anchors the retention window;
            # we join to the user's last_login_at to decide active / returned.
            assigns_resp = (
                db.table("experiment_assignments")
                .select("user_id, assigned_at")
                .eq("experiment_key", experiment_key)
                .eq("cohort", cohort)
                .execute()
            )
            assigns: List[Dict[str, Any]] = assigns_resp.data or []
            user_ids = [a["user_id"] for a in assigns if a.get("user_id")]

            assigned = len(user_ids)
            active_7d = 0
            d1_eligible = d1_retained = 0
            d2_eligible = d2_retained = 0
            d7_eligible = d7_retained = 0

            # Pull last_login_at for the arm's users in one query (chunked if large).
            last_login: Dict[str, Optional[str]] = {}
            for i in range(0, len(user_ids), 200):
                chunk = user_ids[i : i + 200]
                u_resp = (
                    db.table("users")
                    .select("id, last_login_at")
                    .in_("id", chunk)
                    .execute()
                )
                for u in u_resp.data or []:
                    last_login[u["id"]] = u.get("last_login_at")

            for a in assigns:
                uid = a.get("user_id")
                if not uid:
                    continue
                login = last_login.get(uid)
                # Active in the last 7 days (same definition as the aggregate's 7d).
                if login and login >= seven_days_ago:
                    active_7d += 1

                # Retention: eligible once the horizon has fully elapsed since assignment.
                assigned_at = (a.get("assigned_at") or "")[:10]  # YYYY-MM-DD
                if not assigned_at:
                    continue
                try:
                    assigned_day = date.fromisoformat(assigned_at)
                except ValueError:
                    continue

                # D1: assigned at least 1 day ago → eligible; returned if they logged
                # in on/after the day AFTER assignment.
                if (target_date - assigned_day).days >= 1:
                    d1_eligible += 1
                    d1_threshold = (assigned_day + timedelta(days=1)).isoformat()
                    if login and login >= d1_threshold:
                        d1_retained += 1

                # D2: the resurfacing next-day-return horizon (assigned + 2 days).
                if (target_date - assigned_day).days >= 2:
                    d2_eligible += 1
                    d2_threshold = (assigned_day + timedelta(days=2)).isoformat()
                    if login and login >= d2_threshold:
                        d2_retained += 1

                # D7: assigned at least 7 days ago → eligible; returned if they logged
                # in on/after assignment + 7 days.
                if (target_date - assigned_day).days >= 7:
                    d7_eligible += 1
                    d7_threshold = (assigned_day + timedelta(days=7)).isoformat()
                    if login and login >= d7_threshold:
                        d7_retained += 1

            breakdown["cohorts"][cohort] = {
                "assigned": assigned,
                "active_7d": active_7d,
                "d1_eligible": d1_eligible,
                "d1_retained": d1_retained,
                "d1_rate": round(d1_retained / d1_eligible, 4) if d1_eligible else 0.0,
                "d2_eligible": d2_eligible,
                "d2_retained": d2_retained,
                "d2_rate": round(d2_retained / d2_eligible, 4) if d2_eligible else 0.0,
                "d7_eligible": d7_eligible,
                "d7_retained": d7_retained,
                "d7_rate": round(d7_retained / d7_eligible, 4) if d7_eligible else 0.0,
            }

        logger.info(f"Cohort breakdown ({experiment_key}): {breakdown['cohorts']}")
        return breakdown
    except Exception as e:
        # Never break the aggregate on the experiment breakdown — it is additive.
        logger.warning(f"Cohort breakdown failed (non-fatal): {e}")
        return {"experiment_key": experiment_key, "cohorts": {}}


def _compute_resurface_push_d2(db, target_date: date) -> Dict[str, Any]:
    """Push-anchored read of the §6 resurfacing loop: of users SENT a 'resurface_recent'
    push on target_date, how many returned on/after the NEXT day (last_login_at >= day+1).

    The direct "of those we nudged, how many came back" signal. The CAUSAL lift
    (treatment vs held-out control) is the resurface_recent_v0 cohort_breakdown d2_rate
    delta; this is the supplementary absolute rate. Content-free (notification_log
    metadata + last_login_at). Defensive → zeros on any error.
    """
    try:
        day_start = f"{target_date}T00:00:00Z"
        day_end = f"{(target_date + timedelta(days=1))}T00:00:00Z"
        sent_resp = (
            db.table("notification_log")
            .select("user_id")
            .eq("notification_type", "resurface_recent")
            .is_("error", "null")
            .gte("sent_at", day_start)
            .lt("sent_at", day_end)
            .execute()
        )
        sent_users = sorted(
            {r["user_id"] for r in (sent_resp.data or []) if r.get("user_id")}
        )
        if not sent_users:
            return {"sent": 0, "returned_next_day": 0, "rate": 0.0}

        next_day = (target_date + timedelta(days=1)).isoformat()
        returned = 0
        for i in range(0, len(sent_users), 200):
            chunk = sent_users[i : i + 200]
            u_resp = (
                db.table("users").select("id, last_login_at").in_("id", chunk).execute()
            )
            for u in u_resp.data or []:
                login = u.get("last_login_at")
                if login and login >= next_day:
                    returned += 1
        return {
            "sent": len(sent_users),
            "returned_next_day": returned,
            "rate": round(returned / len(sent_users), 4),
        }
    except Exception as e:
        logger.warning(f"resurface push-D2 failed (non-fatal): {e}")
        return {"sent": 0, "returned_next_day": 0, "rate": 0.0}


def _compute_retention_and_funnel(db, target_date: date) -> Dict[str, Any]:
    """CP3 retention instrumentation — D1/D7/D30 retention + DAU + capture→return funnel.

    CONTENT-FREE (docs/PRIVACY_COMPLIANCE_MATRIX.md Row 29): every value here is a
    COUNT or RATE over BEHAVIORAL metadata only —
      - signup timestamps   (users.created_at)
      - return timestamps    (users.last_login_at, kept fresh by migration 055's trigger)
      - usage_event TYPES    (first_run_activated)
    It NEVER reads note content, transcripts, or Lexi queries. The funnel counts THAT a
    capture happened (the first_run_activated event), never WHAT was captured.

    Retention proxy (same approach as _compute_cohort_breakdown): anchored on signup
    (created_at). A user is "retained at DN" if last_login_at >= created_at + N days
    (they returned on or after day N); "eligible at DN" once N full days have elapsed
    since signup. This is the pragmatic curve on the columns we have — NOT a per-day-exact
    cohort table; because last_login_at is the LATEST login it yields the expected
    monotonic D1 >= D7 >= D30 shape. For true scale (10k+ users) move the per-user scan to
    a SQL RPC. Defensive: any failure returns {} so it never breaks the aggregate.
    """
    try:
        # ---- DAU (active today). WAU/MAU reuse the aggregate's 7d/30d counts. ----
        today_start = f"{target_date}T00:00:00Z"
        dau = (
            db.table("users")
            .select("id", count="exact")
            .gte("last_login_at", today_start)
            .execute()
            .count
        ) or 0

        # ---- D1/D7/D30 retention (signup-anchored) ----
        # Pull (created_at, last_login_at) for all users, paginated. Pre-launch scale
        # (<few k) — bounded by a 50k safety cap; documented RPC path for true scale.
        users: List[Dict[str, Any]] = []
        page = 0
        PAGE = 1000
        while True:
            resp = (
                db.table("users")
                .select("created_at, last_login_at")
                .range(page * PAGE, page * PAGE + PAGE - 1)
                .execute()
            )
            rows = resp.data or []
            users.extend(rows)
            if len(rows) < PAGE:
                break
            page += 1
            if page > 50:
                logger.warning("retention: user pagination cap (50k) hit — may undercount")
                break

        horizons = {"d1": 1, "d2": 2, "d7": 7, "d30": 30}
        retention = {k: {"eligible": 0, "retained": 0, "rate": 0.0} for k in horizons}
        for u in users:
            created = (u.get("created_at") or "")[:10]  # YYYY-MM-DD
            if not created:
                continue
            try:
                signup_day = date.fromisoformat(created)
            except ValueError:
                continue
            login = u.get("last_login_at")
            elapsed = (target_date - signup_day).days
            for key, n in horizons.items():
                if elapsed >= n:
                    retention[key]["eligible"] += 1
                    threshold = (signup_day + timedelta(days=n)).isoformat()
                    if login and login >= threshold:
                        retention[key]["retained"] += 1
        for key in horizons:
            e = retention[key]["eligible"]
            retention[key]["rate"] = round(retention[key]["retained"] / e, 4) if e else 0.0

        # ---- capture → return funnel ----
        # "captured" = users who closed their first capture loop (first_run_activated,
        # fired once per user at loop completion — see capture.py _log_first_run_activation).
        # "returned" = of those, logged in on a day AFTER their first activation.
        acts_resp = (
            db.table("usage_events")
            .select("user_id, created_at")
            .eq("event_type", "first_run_activated")
            .execute()
        )
        acts: List[Dict[str, Any]] = acts_resp.data or []
        # Earliest activation timestamp per user.
        first_act: Dict[str, str] = {}
        for a in acts:
            uid, ts = a.get("user_id"), a.get("created_at")
            if not uid or not ts:
                continue
            if uid not in first_act or ts < first_act[uid]:
                first_act[uid] = ts
        captured = len(first_act)

        # last_login_at for activated users (chunked).
        act_user_ids = list(first_act.keys())
        last_login: Dict[str, Optional[str]] = {}
        for i in range(0, len(act_user_ids), 200):
            chunk = act_user_ids[i : i + 200]
            u_resp = (
                db.table("users").select("id, last_login_at").in_("id", chunk).execute()
            )
            for u in u_resp.data or []:
                last_login[u["id"]] = u.get("last_login_at")

        returned = 0
        for uid, act_ts in first_act.items():
            login = last_login.get(uid)
            act_day = (act_ts or "")[:10]
            # Returned = a login on a strictly later calendar day than activation.
            if login and act_day and login[:10] > act_day:
                returned += 1
        funnel = {
            "captured": captured,
            "returned": returned,
            "rate": round(returned / captured, 4) if captured else 0.0,
        }

        metrics = {
            "dau": dau,
            "retention": retention,
            "capture_to_return": funnel,
        }
        logger.info(
            f"Retention/funnel ({target_date}): dau={dau}, "
            f"d1={retention['d1']['rate']}, d7={retention['d7']['rate']}, "
            f"d30={retention['d30']['rate']}, funnel={funnel['rate']}"
        )
        return metrics
    except Exception as e:
        # Additive — never break the aggregate on retention.
        logger.warning(f"Retention/funnel computation failed (non-fatal): {e}")
        return {}


async def aggregate_daily_analytics(target_date: date = None) -> Dict[str, Any]:
    """
    Aggregate analytics metrics for a specific date.
    
    This function:
    1. Queries source tables (users, transcripts, knowledge_graph_nodes)
    2. Calculates daily metrics (counts, growth, activity)
    3. Inserts/updates snapshot in analytics_daily_snapshots table
    
    Args:
        target_date: Date to aggregate metrics for (default: today)
        
    Returns:
        Dictionary with aggregated metrics
        
    Raises:
        Exception: If database queries fail
        
    Example:
        >>> metrics = await aggregate_daily_analytics(date(2026, 2, 13))
        >>> print(f"Total users: {metrics['total_users']}")
    """
    if target_date is None:
        target_date = date.today()
    
    logger.info(f"Starting daily analytics aggregation for {target_date}")
    
    try:
        # Get Supabase client (service role to bypass RLS)
        db = get_supabase_client(use_service_role=True)
        
        # ====================================================================
        # USER METRICS
        # ====================================================================
        
        # Total registered users (cumulative)
        total_users_response = db.table("users").select("id", count="exact").execute()
        total_users = total_users_response.count
        
        # Active users in last 7 days
        seven_days_ago = target_date - timedelta(days=7)
        active_7d_response = db.table("users").select(
            "id", count="exact"
        ).gte("last_login_at", seven_days_ago.isoformat()).execute()
        active_users_7d = active_7d_response.count
        
        # Active users in last 30 days
        thirty_days_ago = target_date - timedelta(days=30)
        active_30d_response = db.table("users").select(
            "id", count="exact"
        ).gte("last_login_at", thirty_days_ago.isoformat()).execute()
        active_users_30d = active_30d_response.count
        
        # New users registered today
        new_users_response = db.table("users").select(
            "id", count="exact"
        ).gte("created_at", f"{target_date}T00:00:00Z").lt(
            "created_at", f"{target_date + timedelta(days=1)}T00:00:00Z"
        ).execute()
        new_users_today = new_users_response.count
        
        logger.info(f"User metrics: total={total_users}, active_7d={active_users_7d}, "
                   f"active_30d={active_users_30d}, new_today={new_users_today}")
        
        # ====================================================================
        # CONTENT METRICS
        # ====================================================================
        
        # Total transcripts created (cumulative)
        total_transcripts_response = db.table("transcripts").select("id", count="exact").execute()
        total_transcripts = total_transcripts_response.count
        
        # Total knowledge nodes (cumulative)
        total_nodes_response = db.table("knowledge_nodes").select("id", count="exact").execute()
        total_knowledge_nodes = total_nodes_response.count
        
        # Transcripts created today
        transcripts_today_response = db.table("transcripts").select(
            "id", count="exact"
        ).gte("created_at", f"{target_date}T00:00:00Z").lt(
            "created_at", f"{target_date + timedelta(days=1)}T00:00:00Z"
        ).execute()
        transcripts_created_today = transcripts_today_response.count
        
        # Knowledge nodes created today
        nodes_today_response = db.table("knowledge_nodes").select(
            "id", count="exact"
        ).gte("created_at", f"{target_date}T00:00:00Z").lt(
            "created_at", f"{target_date + timedelta(days=1)}T00:00:00Z"
        ).execute()
        knowledge_nodes_created_today = nodes_today_response.count
        
        logger.info(f"Content metrics: transcripts={total_transcripts}, nodes={total_knowledge_nodes}, "
                   f"transcripts_today={transcripts_created_today}, nodes_today={knowledge_nodes_created_today}")
        
        # ====================================================================
        # SYSTEM HEALTH METRICS (Placeholder - Implement in Phase 10.2)
        # ====================================================================
        
        # TODO Phase 10.2: Query S3 API for total storage
        total_storage_gb = Decimal("0.0")
        
        # TODO Phase 10.2: Query error logs for 24h error rate
        api_error_rate_24h = Decimal("0.0")
        
        # TODO Phase 10.2: Query pg_stat_statements for P95 query latency
        avg_query_latency_ms = Decimal("0.0")
        
        logger.info(f"System metrics: storage={total_storage_gb}GB, "
                   f"error_rate={api_error_rate_24h}%, latency={avg_query_latency_ms}ms")
        
        # ====================================================================
        # INSERT/UPDATE SNAPSHOT
        # ====================================================================
        
        snapshot_data = {
            "snapshot_date": target_date.isoformat(),
            "total_users": total_users,
            "active_users_7d": active_users_7d,
            "active_users_30d": active_users_30d,
            "new_users_today": new_users_today,
            "total_transcripts": total_transcripts,
            "total_knowledge_nodes": total_knowledge_nodes,
            "transcripts_created_today": transcripts_created_today,
            "knowledge_nodes_created_today": knowledge_nodes_created_today,
            "total_storage_gb": float(total_storage_gb),
            "api_error_rate_24h": float(api_error_rate_24h),
            "avg_query_latency_ms": float(avg_query_latency_ms),
        }
        
        # Upsert snapshot (insert or update if exists)
        db.table("analytics_daily_snapshots").upsert(
            snapshot_data,
            on_conflict="snapshot_date"
        ).execute()

        logger.info(f"✅ Analytics snapshot saved for {target_date}")

        # ====================================================================
        # A/B COHORT BREAKDOWN (STEP 3b) — additive, never persisted into the
        # snapshot row (keeps the existing snapshot schema/on_conflict intact).
        # Returned alongside the aggregate so the founder dashboard / analysis can
        # split active-users + D1/D7 by the follow-up engine arm.
        # ====================================================================
        cohort_breakdown = _compute_cohort_breakdown(db, target_date)
        # §6 resurfacing D2 holdout: the resurface_recent_v0 arm split (treatment gets
        # the push, control held out — the d2_rate delta is the causal return lift) plus
        # the push-anchored next-day-return rate (of those actually nudged, who came back).
        resurface_breakdown = _compute_cohort_breakdown(db, target_date, RESURFACE_EXPERIMENT)
        resurface_push_d2 = _compute_resurface_push_d2(db, target_date)

        # ====================================================================
        # CP3 RETENTION INSTRUMENTATION (content-free — Privacy Matrix Row 29).
        # D1/D7/D30 + DAU + capture→return funnel. WAU/MAU reuse the 7d/30d counts
        # above. Persisted into the additive retention_metrics JSONB column so the
        # daily snapshots form a retention CURVE over time (the YC dependency).
        # ====================================================================
        retention_funnel = _compute_retention_and_funnel(db, target_date)
        retention_metrics = {
            **retention_funnel,
            "wau": active_users_7d,
            "mau": active_users_30d,
            "cohort_breakdown": cohort_breakdown,
            "resurface_breakdown": resurface_breakdown,
            "resurface_push_d2": resurface_push_d2,
        }

        # Persist via a SEPARATE, defensive update — decoupled from the core upsert so
        # that if migration 058 (retention_metrics column) is not yet applied, the core
        # snapshot still succeeds and only this enrichment is skipped (logged).
        try:
            db.table("analytics_daily_snapshots").update(
                {"retention_metrics": retention_metrics}
            ).eq("snapshot_date", target_date.isoformat()).execute()
        except Exception as e:
            logger.warning(
                f"retention_metrics persist skipped (migration 058 applied? non-fatal): {e}"
            )

        # Return the aggregate UNCHANGED plus the additive breakdowns.
        return {
            **snapshot_data,
            "cohort_breakdown": cohort_breakdown,
            "retention_metrics": retention_metrics,
        }
        
    except Exception as e:
        logger.error(f"❌ Failed to aggregate analytics for {target_date}: {e}", exc_info=True)
        raise


async def backfill_analytics(days: int = 7) -> None:
    """
    Backfill analytics snapshots for the last N days.
    
    Useful for:
    - Initial setup (populate historical data)
    - Recovering from failed cron jobs
    - Testing with historical data
    
    Args:
        days: Number of days to backfill (default: 7)
        
    Example:
        >>> await backfill_analytics(30)  # Backfill last 30 days
    """
    logger.info(f"Starting analytics backfill for last {days} days")
    
    today = date.today()
    failed_dates = []
    
    for i in range(days):
        target_date = today - timedelta(days=i)
        try:
            await aggregate_daily_analytics(target_date)
            logger.info(f"✅ Backfilled {target_date}")
        except Exception as e:
            logger.error(f"❌ Failed to backfill {target_date}: {e}")
            failed_dates.append(target_date)
    
    if failed_dates:
        logger.warning(f"⚠️  Backfill completed with {len(failed_dates)} failures: {failed_dates}")
    else:
        logger.info(f"✅ Backfill completed successfully for {days} days")


def get_latest_snapshot() -> Dict[str, Any]:
    """
    Get the most recent analytics snapshot (synchronous).
    
    Returns:
        Dictionary with latest snapshot data, or None if no snapshots exist
        
    Example:
        >>> latest = get_latest_snapshot()
        >>> print(f"Total users: {latest['total_users']}")
    """
    try:
        db = get_supabase_client(use_service_role=True)
        
        response = db.table("analytics_daily_snapshots").select("*").order(
            "snapshot_date", desc=True
        ).limit(1).execute()
        
        if response.data:
            return response.data[0]
        else:
            logger.warning("No analytics snapshots found in database")
            return None
            
    except Exception as e:
        logger.error(f"Failed to get latest snapshot: {e}", exc_info=True)
        raise


if __name__ == "__main__":
    """
    Run analytics aggregation manually for testing.
    
    Usage:
        python -m core.jobs.analytics_aggregator
    """
    import asyncio
    
    logging.basicConfig(level=logging.INFO)
    
    print("🚀 Running manual analytics aggregation...")
    asyncio.run(aggregate_daily_analytics())
    print("✅ Done!")

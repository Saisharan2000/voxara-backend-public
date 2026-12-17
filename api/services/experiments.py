"""
Experiment assignment service — deterministic, stable A/B cohorts.

A tiny, reusable layer over the experiment_assignments table (migration 056).
The first consumer is the follow-up engine A/B test:

    experiment_key = 'followup_engine_v0', 50/50:
      treatment → gets the follow-up engine (_reflect_via_engine path),
      control   → keeps the EXISTING one-shot reflect (status-quo holdout).

Why this isolates the lift: control runs the SHIPPED behavior, so a split of
D1/D7 retention by arm measures the engine's INCREMENTAL effect over status quo,
not the effect of "reflect at all".

Two guarantees:
  1. DETERMINISTIC — the cohort is a stable hash of f"{experiment_key}:{user_id}"
     (even/odd → ~50/50). NO randomness, so it is reproducible and testable.
  2. STABLE — once a row exists we return it and never reassign, so a user can
     never flip arms (the unique(user_id, experiment_key) constraint backs this
     up at the DB level too).

FAIL-OPEN: any error (DB down, unresolvable id, etc.) returns 'control'. The
caller (capture.py) treats control as the legacy path, so a failure here can
NEVER break the capture flow — it just degrades to the shipped behavior.

DB access goes through the admin client + run_sync (sync client in an async
context — the codebase convention).
"""

import hashlib
import logging
from typing import Optional

from auth.client import get_supabase_admin
from core.database.async_utils import run_sync

logger = logging.getLogger(__name__)

# The first (and currently only) experiment. Other experiments can reuse the same
# table/service by passing a different experiment_key.
FOLLOWUP_ENGINE_EXPERIMENT = "followup_engine_v0"
# Resurfacing D2 holdout (rich_moments 'resurface_recent'): 50/50, treatment gets the
# time-based resurfacing push, control never does → clean causal next-day-return read.
RESURFACE_EXPERIMENT = "resurface_recent_v0"

COHORT_TREATMENT = "treatment"
COHORT_CONTROL = "control"


def _deterministic_cohort(user_id_internal: str, experiment_key: str) -> str:
    """Map (experiment, user) → 'treatment'|'control' deterministically (~50/50).

    Stable hash of f"{experiment_key}:{user_id}" → an integer → even=treatment,
    odd=control. SHA-256 (not Python's salted hash()) so the result is identical
    across processes/runs — reproducible and unit-testable. ~50/50 because the
    low bit of a good hash is uniform.
    """
    digest = hashlib.sha256(f"{experiment_key}:{user_id_internal}".encode("utf-8")).hexdigest()
    # Use the full digest as an int; the parity of the low bit is the coin flip.
    return COHORT_TREATMENT if (int(digest, 16) & 1) == 0 else COHORT_CONTROL


def _read_existing_cohort(user_id_internal: str, experiment_key: str) -> Optional[str]:
    """Return the stored cohort for this (user, experiment), or None if unassigned.

    Sync — call via run_sync. Returns None on any error so the caller falls
    through to assignment (the unique constraint still prevents a duplicate).
    """
    try:
        admin = get_supabase_admin()
        resp = (
            admin.table("experiment_assignments")
            .select("cohort")
            .eq("user_id", user_id_internal)
            .eq("experiment_key", experiment_key)
            .limit(1)
            .execute()
        )
        if resp and resp.data:
            return resp.data[0].get("cohort")
        return None
    except Exception as exc:
        logger.warning("[experiments] read existing cohort failed: %s", exc)
        return None


def _persist_cohort(user_id_internal: str, experiment_key: str, cohort: str) -> str:
    """Insert the assignment row; return the cohort that is actually in force.

    Sync — call via run_sync. Handles the race where a concurrent request already
    inserted the row (unique violation): on insert failure we re-read and return
    the stored cohort so the two requests agree. If even the re-read fails, fall
    back to the deterministic cohort we computed (still stable for this user).
    """
    try:
        admin = get_supabase_admin()
        admin.table("experiment_assignments").insert(
            {
                "user_id": user_id_internal,
                "experiment_key": experiment_key,
                "cohort": cohort,
            }
        ).execute()
        return cohort
    except Exception as exc:
        # Most likely a unique-constraint race — the row already exists. Re-read it
        # so both requests converge on the same arm. The deterministic cohort is
        # the same value anyway, so this is belt-and-suspenders.
        logger.info("[experiments] insert raced/failed, re-reading: %s", exc)
        existing = _read_existing_cohort(user_id_internal, experiment_key)
        return existing or cohort


async def get_or_assign_cohort(
    user_id_internal: str,
    experiment_key: str = FOLLOWUP_ENGINE_EXPERIMENT,
) -> str:
    """Return this user's cohort for an experiment, assigning it once if needed.

    Read-before-assign: if a row exists return it (STABLE — never reassign); else
    compute the DETERMINISTIC cohort, persist it, and return it.

    FAIL-OPEN: on any error (including a missing/None user id) return 'control'.
    The caller maps control → the legacy path, so a failure here degrades to the
    shipped behavior and never breaks capture.

    Args:
        user_id_internal: the INTERNAL public.users.id (already resolved by the
            caller). A falsy value short-circuits to 'control'.
        experiment_key: the experiment to assign for (default followup_engine_v0).

    Returns:
        'treatment' or 'control' (always — never raises).
    """
    if not user_id_internal:
        # No user → cannot assign stably; treat as control (legacy path).
        return COHORT_CONTROL

    try:
        existing = await run_sync(_read_existing_cohort, user_id_internal, experiment_key)
        if existing in (COHORT_TREATMENT, COHORT_CONTROL):
            return existing

        cohort = _deterministic_cohort(user_id_internal, experiment_key)
        return await run_sync(_persist_cohort, user_id_internal, experiment_key, cohort)
    except Exception as exc:
        logger.warning("[experiments] get_or_assign_cohort failed (fail-open → control): %s", exc)
        return COHORT_CONTROL


def get_or_assign_cohort_sync(
    user_id_internal: str,
    experiment_key: str = FOLLOWUP_ENGINE_EXPERIMENT,
) -> str:
    """Sync twin of get_or_assign_cohort — for sync callers (e.g. the rich-moments
    scheduler evaluators). Same read-before-assign + deterministic + FAIL-OPEN→control.
    """
    if not user_id_internal:
        return COHORT_CONTROL
    try:
        existing = _read_existing_cohort(user_id_internal, experiment_key)
        if existing in (COHORT_TREATMENT, COHORT_CONTROL):
            return existing
        cohort = _deterministic_cohort(user_id_internal, experiment_key)
        return _persist_cohort(user_id_internal, experiment_key, cohort)
    except Exception as exc:
        logger.warning("[experiments] get_or_assign_cohort_sync failed (→ control): %s", exc)
        return COHORT_CONTROL

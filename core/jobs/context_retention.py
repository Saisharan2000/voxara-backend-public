"""
Context-Layer Retention Job (Context Layer v0.1 — Slice S4).

Daily sweep that purges expired context-graph threads. Two steps, both fully
fail-safe (never raises to the scheduler):

  1. sweep_stale()    — idle OPEN threads (> STALE_IDLE_DAYS) → 'dormant'.
  2. purge_expired()  — closed threads (complete/dormant) idle past the retention
                        window (CONTEXT_RETENTION_DAYS, default 90) are hard-deleted
                        along with their edges and now-orphaned messages.

Retention is the privacy-gate completion: closed threads carry only ciphertext
nobody will follow up on, so they are removed on a schedule (design A.3).

The follow-up engine is OFF (not wired to capture/Lexi) until the gate clears, so
in practice this job is a no-op today — but it is wired now so retention is in
place the moment the engine turns on. Skips cleanly when CONTEXT_LAYER_ENC_KEY is
unset (the ThreadService can be built, but there is nothing to purge).
"""

import logging
from typing import Dict

from api.services.followup_engine import (
    CONTEXT_RETENTION_DAYS,
    get_thread_service,
)

logger = logging.getLogger(__name__)


async def purge_expired_context() -> Dict[str, int]:
    """Daily context-layer retention sweep. Returns {swept, purged}. Never raises."""
    swept = 0
    purged = 0
    try:
        svc = get_thread_service()
    except Exception as exc:
        logger.warning("[ContextRetention] could not build ThreadService: %s", exc)
        return {"swept": 0, "purged": 0}

    try:
        swept = await svc.sweep_stale()
    except Exception as exc:
        logger.warning("[ContextRetention] sweep_stale failed: %s", exc)

    try:
        purged = await svc.purge_expired(retention_days=CONTEXT_RETENTION_DAYS)
    except Exception as exc:
        logger.warning("[ContextRetention] purge_expired failed: %s", exc)

    logger.info(
        "[ContextRetention] complete: swept=%s purged=%s (retention=%sd)",
        swept,
        purged,
        CONTEXT_RETENTION_DAYS,
    )
    return {"swept": swept, "purged": purged}

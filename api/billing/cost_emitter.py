"""
Track 43 Phase 5: Fire-and-forget cost event emitter.

Usage:
    emit_cost_event(user_id="...", provider="groq", model="llama-3.3-70b-versatile",
                    operation="llm_query", units=500, unit_type="tokens", cost_usd=0.00029)
"""

import asyncio
import logging
from typing import Optional

from auth.client import get_supabase_admin
from core.database.async_utils import run_sync

logger = logging.getLogger(__name__)


def emit_cost_event(
    *,
    user_id: Optional[str],
    provider: str,
    model: Optional[str],
    operation: str,
    units: float,
    unit_type: str,
    cost_usd: float,
) -> None:
    """
    Fire-and-forget: insert a cost_events row in the background.

    Failures are logged but never raised — this must never block the request path.
    """

    async def _emit():
        try:
            supabase = get_supabase_admin()
            await run_sync(
                lambda: supabase.table("cost_events").insert({
                    "user_id": user_id,
                    "provider": provider,
                    "model": model,
                    "operation": operation,
                    "units": units,
                    "unit_type": unit_type,
                    "cost_usd": cost_usd,
                }).execute()
            )
        except Exception as exc:
            logger.debug("cost_event insert failed (non-fatal): %s", exc)

    try:
        loop = asyncio.get_running_loop()
        loop.create_task(_emit())
    except RuntimeError:
        # No running loop — skip silently (happens in sync tests)
        pass

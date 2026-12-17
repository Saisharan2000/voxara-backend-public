"""
Feedback Auto-Close — P1-A1-015

Closes feedback items that have been in 'resolved' status for 24+ hours.
Runs every hour via scheduler.
"""

import logging
from datetime import datetime, timedelta, timezone

from core.database.connection import get_supabase_client

logger = logging.getLogger(__name__)

AUTOCLOSE_AFTER_HOURS = 24


async def autoclose_resolved_feedback() -> None:
    """Close feedback items resolved more than 24 hours ago."""
    try:
        supabase = get_supabase_client(use_service_role=True)
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=AUTOCLOSE_AFTER_HOURS)).isoformat()

        result = (
            supabase.table("user_feedback")
            .update({"status": "closed"})
            .eq("status", "resolved")
            .lt("resolved_at", cutoff)
            .execute()
        )

        closed_count = len(result.data) if result.data else 0
        if closed_count > 0:
            logger.info("[FEEDBACK AUTOCLOSE] Closed %d resolved feedback item(s)", closed_count)

    except Exception as exc:
        logger.error("[FEEDBACK AUTOCLOSE] Failed: %s", exc)

"""
Feedback Monitor — P0-A1-010

Polls `user_feedback` every 15 minutes for high/critical severity unprocessed rows.
On match: logs at CRITICAL level + optionally POSTs to ALERT_WEBHOOK_URL.
Marks rows as processed after alerting.
"""

import logging
import os
from typing import Optional

import httpx

from core.database.connection import get_supabase_client

logger = logging.getLogger(__name__)

POLL_SEVERITIES = ("high", "critical")
ALERT_WEBHOOK_URL: Optional[str] = os.getenv("ALERT_WEBHOOK_URL")
TELEGRAM_CHAT_ID: Optional[str] = os.getenv("TELEGRAM_CHAT_ID")


async def check_high_severity_feedback() -> None:
    """Poll for unprocessed high/critical feedback and alert."""
    try:
        supabase = get_supabase_client(use_service_role=True)

        resp = (
            supabase.table("user_feedback")
            .select("id, severity, subject, message, feedback_type, created_at")
            .in_("severity", list(POLL_SEVERITIES))
            .eq("processed", False)
            .order("created_at", desc=False)
            .limit(50)
            .execute()
        )

        rows = resp.data or []
        if not rows:
            return

        for row in rows:
            logger.critical(
                "[FEEDBACK ALERT] severity=%s type=%s subject='%s' message='%s' id=%s created_at=%s",
                row["severity"],
                row["feedback_type"],
                row.get("subject", ""),
                row.get("message", "")[:200],
                row["id"],
                row["created_at"],
            )

        # POST to webhook if configured
        if ALERT_WEBHOOK_URL:
            await _post_webhook(rows)

        # Mark all alerted rows as processed
        row_ids = [row["id"] for row in rows]
        supabase.table("user_feedback").update(
            {"processed": True}
        ).in_("id", row_ids).execute()

        logger.info(
            "[FEEDBACK MONITOR] Processed %d high-severity feedback item(s)", len(rows)
        )

    except Exception as exc:
        logger.error("[FEEDBACK MONITOR] Poll failed: %s", exc)


async def _post_webhook(rows: list) -> None:
    """POST alert summary to configured webhook URL (Telegram or Discord)."""
    try:
        summary = "\n".join(
            f"[{r['severity'].upper()}] {r.get('subject', 'No subject')}: {r.get('message', '')[:100]}"
            for r in rows
        )
        is_telegram = "api.telegram.org" in ALERT_WEBHOOK_URL
        async with httpx.AsyncClient(timeout=10.0) as client:
            if is_telegram and TELEGRAM_CHAT_ID:
                text = f"Voxara Feedback Alert ({len(rows)} item(s)):\n\n{summary}"
                await client.post(ALERT_WEBHOOK_URL, json={
                    "chat_id": TELEGRAM_CHAT_ID,
                    "text": text,
                })
            else:
                payload = {
                    "content": f"**Voxara Feedback Alert** ({len(rows)} item(s)):\n```\n{summary}\n```"
                }
                await client.post(ALERT_WEBHOOK_URL, json=payload)
    except Exception as exc:
        logger.warning("[FEEDBACK MONITOR] Webhook POST failed: %s", exc)

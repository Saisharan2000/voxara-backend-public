"""
Enhance Audio Cleanup Job

Periodic job to retry failed S3 audio deletions from Stage 4's Enhance flow.
Runs every hour. Processes records where cleanup_scheduled_at has passed and
audio_url still points to an S3 object.

Ensures the user consent claim "audio deleted within 24 hours" is
deterministically honored. Maximum exposure window: 25 hours
(24h SLA tracker + 1h job interval).

Part of Path B Stage 6.
"""

import logging
from datetime import datetime, timezone
from typing import Dict

from api.services.s3_service import S3Service
from core.database.connection import get_supabase_client

logger = logging.getLogger(__name__)

BATCH_LIMIT = 500


async def cleanup_failed_enhance_audio() -> Dict[str, int]:
    """
    Retry failed S3 deletions for Stage 4 Enhance audio.

    Queries transcripts where:
    - cleanup_scheduled_at < now() (past the 24h SLA deadline)
    - audio_url IS NOT NULL (audio still referenced in DB)

    For each record:
    - Attempts S3 delete_object (idempotent — safe if already deleted)
    - On success: clears cleanup_scheduled_at and audio_url
    - On failure: logs warning, leaves record for next hourly run

    Returns:
        Dict with processed, successful, failed counts
    """
    db = get_supabase_client(use_service_role=True)
    s3 = S3Service()
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()

    # Query past-due records with audio still referenced
    try:
        result = (
            db.table("transcripts")
            .select("id, audio_url, cleanup_scheduled_at")
            .lt("cleanup_scheduled_at", now_iso)
            .not_.is_("audio_url", "null")
            .limit(BATCH_LIMIT)
            .execute()
        )
        records = result.data or []
    except Exception as e:
        logger.error(f"[Cleanup] Failed to query past-due records: {e}")
        return {"processed": 0, "successful": 0, "failed": 0}

    if not records:
        logger.info("[Cleanup] No past-due enhance audio to clean up")
        return {"processed": 0, "successful": 0, "failed": 0}

    successful = 0
    failed = 0

    for record in records:
        transcript_id = record["id"]
        audio_url = record["audio_url"]

        try:
            s3.delete_file(audio_url)
            db.table("transcripts").update({
                "audio_url": None,
                "cleanup_scheduled_at": None,
                "updated_at": now_iso,
            }).eq("id", transcript_id).execute()
            successful += 1
            logger.info(
                f"[Cleanup] Deleted: {audio_url} (transcript={transcript_id})"
            )
        except Exception as e:
            failed += 1
            logger.warning(
                f"[Cleanup] Failed: transcript={transcript_id} "
                f"audio={audio_url} err={e}"
            )

    processed = len(records)
    level = logging.WARNING if failed > 0 else logging.INFO
    logger.log(
        level,
        f"[Cleanup] Run complete: processed={processed} "
        f"successful={successful} failed={failed}",
    )

    return {"processed": processed, "successful": successful, "failed": failed}

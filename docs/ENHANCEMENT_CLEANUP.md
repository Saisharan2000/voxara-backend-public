# Enhancement Audio Cleanup (Stage 6)

## Why 24-Hour SLA Matters

Stage 4's Enhance flow uploads user audio to S3 `temp/` prefix for Deepgram processing. The consent dialog promises: **"audio deleted within 24 hours."** Stage 6 ensures this claim is deterministically honored even when immediate deletion fails.

## Architecture

```
Stage 4 Flow:
  1. Frontend uploads audio to S3 temp/ via presigned URL
  2. Backend sets cleanup_scheduled_at = now + 24h on transcript record
  3. Backend downloads from S3 -> sends to Deepgram -> attempts immediate S3 delete
  4. If immediate delete fails: cleanup_scheduled_at stays set for Stage 6

Stage 6 Cleanup Job:
  - Runs every 1 hour via APScheduler (IntervalTrigger)
  - Queries: cleanup_scheduled_at < now() AND audio_url IS NOT NULL
  - For each record: S3 delete -> clear cleanup_scheduled_at + audio_url
  - Failed deletes: logged, left for next hourly run
```

## Maximum Data Exposure Window

| Component | Duration |
|-----------|----------|
| 24h SLA tracker (`cleanup_scheduled_at`) | 24 hours |
| Job interval | 1 hour |
| **Maximum total** | **25 hours** |

After 25 hours, the cleanup job guarantees the audio has been processed (deleted or retried). In practice, most audio is deleted immediately after Deepgram processing (within seconds).

## S3 Lifecycle Policy (Backstop)

The S3 `temp/` prefix has a 1-day lifecycle expiration rule as a catastrophic-failure backstop. If both the immediate delete AND all cleanup job retries fail, S3 will auto-delete after 1 day.

| Layer | Mechanism | Trigger |
|-------|-----------|---------|
| Primary | Immediate S3 delete after Deepgram | Same request |
| Secondary | Stage 6 cleanup job | Every 1 hour |
| Backstop | S3 lifecycle `temp/` expiration | 1 day |

## Monitoring

The cleanup job logs at INFO level on each run:
```
[Cleanup] Run complete: processed=N successful=N failed=N
```

If any deletes fail, it logs at WARNING level. Growing failed counts across multiple runs indicate a systemic S3 issue requiring investigation.

## Note on Stage 5

Stage 5 (non-English transcription and Lexi voice) streams audio directly to Deepgram in-memory. No S3 storage is involved. Stage 6 only handles Stage 4 Enhance audio.

## Files

| File | Purpose |
|------|---------|
| `core/jobs/cleanup_enhance_audio.py` | Cleanup job implementation |
| `core/jobs/scheduler.py` | Job registration (IntervalTrigger, 1h) |
| `tests/test_cleanup_job.py` | 9 unit tests |
| `core/config/s3_config.py` | Lifecycle policy reference (1-day temp/) |

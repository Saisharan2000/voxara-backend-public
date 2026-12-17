"""
Job Scheduler

Manages all scheduled jobs (cron jobs) for the application.
Uses APScheduler for reliable job scheduling.

Part of Track 10: Founder Analytics Dashboard - Phase 10.1
"""

import logging
import sys
from typing import Optional
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.jobstores.memory import MemoryJobStore

from core.jobs.analytics_aggregator import aggregate_daily_analytics
from core.jobs.cleanup_enhance_audio import cleanup_failed_enhance_audio
from core.jobs.feedback_monitor import check_high_severity_feedback
from core.jobs.feedback_autoclose import autoclose_resolved_feedback
from core.jobs.digest_generator import generate_digests
from core.jobs.subscription_reconciler import reconcile_subscriptions
from core.jobs.rich_moments import generate_rich_moments
from core.jobs.context_retention import purge_expired_context

logger = logging.getLogger(__name__)

# Global scheduler instance
_scheduler: Optional[AsyncIOScheduler] = None


def init_scheduler() -> AsyncIOScheduler:
    """
    Initialize and start the job scheduler.
    
    Registers all scheduled jobs:
    - Daily analytics aggregation (12:05 AM UTC)
    - Future jobs can be added here
    
    Returns:
        AsyncIOScheduler instance
        
    Example:
        >>> scheduler = init_scheduler()
        >>> # Scheduler is now running in background
    """
    global _scheduler
    
    if _scheduler is not None:
        logger.warning("Scheduler already initialized")
        return _scheduler
    
    logger.info("Initializing job scheduler...")

    # Observability: route core.jobs.* INFO logs (scheduler + every job) to stdout
    # so registrations and sends are visible in `docker logs`. Scoped to the
    # core.jobs logger (propagate=False) so the root/uvicorn config is untouched.
    _jobs_log = logging.getLogger("core.jobs")
    if not any(isinstance(h, logging.StreamHandler) for h in _jobs_log.handlers):
        _h = logging.StreamHandler(sys.stdout)
        _h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        _jobs_log.addHandler(_h)
    _jobs_log.setLevel(logging.INFO)
    _jobs_log.propagate = False

    # Create scheduler with memory job store
    jobstores = {
        'default': MemoryJobStore()
    }
    
    _scheduler = AsyncIOScheduler(jobstores=jobstores)
    
    # ========================================================================
    # REGISTER JOBS
    # ========================================================================
    
    # Job 1: Daily Analytics Aggregation
    # Runs at 12:05 AM UTC every day
    _scheduler.add_job(
        aggregate_daily_analytics,
        trigger=CronTrigger(hour=0, minute=5, timezone='UTC'),
        id='daily_analytics_aggregation',
        name='Daily Analytics Aggregation',
        replace_existing=True,
        misfire_grace_time=3600,  # Allow 1 hour delay if server was down
    )
    logger.info("✅ Registered job: Daily Analytics Aggregation (12:05 AM UTC)")
    
    # Job 2: Enhance Audio S3 Cleanup (Stage 6)
    # Runs every hour — retries failed S3 deletes from Stage 4 Enhance flow.
    # Ensures "audio deleted within 24 hours" consent claim is honored.
    _scheduler.add_job(
        cleanup_failed_enhance_audio,
        trigger=IntervalTrigger(hours=1),
        id='cleanup_enhance_audio',
        name='Enhance Audio S3 Cleanup',
        replace_existing=True,
        misfire_grace_time=3600,
    )
    logger.info("Registered job: Enhance Audio S3 Cleanup (every 1 hour)")

    # Job 3: Feedback Monitor (P0-A1-010)
    # Polls every 15 minutes for unprocessed high/critical severity feedback.
    _scheduler.add_job(
        check_high_severity_feedback,
        trigger=IntervalTrigger(minutes=15),
        id='feedback_monitor',
        name='High-Severity Feedback Monitor',
        replace_existing=True,
        misfire_grace_time=900,
    )
    logger.info("Registered job: High-Severity Feedback Monitor (every 15 min)")

    # Job 4: Feedback Auto-Close (P1-A1-015)
    # Closes feedback items in 'resolved' status for 24+ hours.
    _scheduler.add_job(
        autoclose_resolved_feedback,
        trigger=IntervalTrigger(hours=1),
        id='feedback_autoclose',
        name='Feedback Auto-Close',
        replace_existing=True,
        misfire_grace_time=3600,
    )
    logger.info("Registered job: Feedback Auto-Close (every 1 hour)")

    # Job 5: Daily Knowledge Digest (P1-A1-017)
    # Runs every 15 minutes — checks each user's preferred_time + timezone.
    _scheduler.add_job(
        generate_digests,
        trigger=IntervalTrigger(minutes=15),
        id='daily_digest',
        name='Daily Knowledge Digest',
        replace_existing=True,
        misfire_grace_time=900,
    )
    logger.info("Registered job: Daily Knowledge Digest (every 15 min)")

    # Job 6: Subscription Expiry Reconciler (revenue-integrity backstop)
    # Runs daily at 02:30 AM UTC. No-op unless REVENUECAT_API_KEY is configured.
    # Backstop for missed RevenueCat EXPIRATION webhooks — downgrades only users
    # RevenueCat confirms are inactive (never on uncertainty). See TODO.md.
    _scheduler.add_job(
        reconcile_subscriptions,
        trigger=CronTrigger(hour=2, minute=30, timezone='UTC'),
        id='subscription_reconciler',
        name='Subscription Expiry Reconciler',
        replace_existing=True,
        misfire_grace_time=3600,
    )
    logger.info("Registered job: Subscription Expiry Reconciler (02:30 AM UTC, gated on REVENUECAT_API_KEY)")

    # Job 7: Rich-moment notifications (spec 09-notifications)
    # Runs every 30 minutes — sends at most one gentle resurfacing push per user
    # in their local morning window (on_this_day / thinking_of_you / quiet_nudge).
    # Metadata-only (no decryption); per-user opt in/out via
    # notification_type_preferences. Fully fail-safe (never throws to scheduler).
    _scheduler.add_job(
        generate_rich_moments,
        trigger=IntervalTrigger(minutes=30),
        id='rich_moments',
        name='Rich-Moment Notifications',
        replace_existing=True,
        misfire_grace_time=900,
    )
    logger.info("Registered job: Rich-Moment Notifications (every 30 min)")

    # Job 8: Context-Layer Retention (context layer v0.1, S4)
    # Runs daily at 03:15 AM UTC. Sweeps idle OPEN context threads → dormant, then
    # hard-purges closed (complete/dormant) threads older than CONTEXT_RETENTION_DAYS
    # (default 90) with their edges + orphaned messages. Fully fail-safe; no-op while
    # the follow-up engine is OFF. See core/jobs/context_retention.py.
    _scheduler.add_job(
        purge_expired_context,
        trigger=CronTrigger(hour=3, minute=15, timezone='UTC'),
        id='context_retention',
        name='Context-Layer Retention Purge',
        replace_existing=True,
        misfire_grace_time=3600,
    )
    logger.info("Registered job: Context-Layer Retention Purge (03:15 AM UTC, 90d default)")

    # Start the scheduler
    _scheduler.start()
    logger.info("🚀 Job scheduler started successfully")
    
    return _scheduler


def get_scheduler() -> Optional[AsyncIOScheduler]:
    """
    Get the global scheduler instance.
    
    Returns:
        AsyncIOScheduler instance, or None if not initialized
        
    Example:
        >>> scheduler = get_scheduler()
        >>> if scheduler:
        >>>     print(f"Scheduler running: {scheduler.running}")
    """
    return _scheduler


def shutdown_scheduler() -> None:
    """
    Shutdown the job scheduler gracefully.
    
    Waits for all running jobs to complete before shutting down.
    Should be called during application shutdown.
    
    Example:
        >>> shutdown_scheduler()
        >>> # All jobs stopped, scheduler shutdown complete
    """
    global _scheduler
    
    if _scheduler is None:
        logger.warning("Scheduler not initialized, nothing to shutdown")
        return
    
    logger.info("Shutting down job scheduler...")
    _scheduler.shutdown(wait=True)
    _scheduler = None
    logger.info("✅ Job scheduler shutdown complete")


def list_jobs() -> list:
    """
    List all registered jobs.
    
    Returns:
        List of job dictionaries with id, name, next_run_time
        
    Example:
        >>> jobs = list_jobs()
        >>> for job in jobs:
        >>>     print(f"{job['name']}: Next run at {job['next_run_time']}")
    """
    if _scheduler is None:
        logger.warning("Scheduler not initialized")
        return []
    
    jobs = []
    for job in _scheduler.get_jobs():
        jobs.append({
            'id': job.id,
            'name': job.name,
            'next_run_time': job.next_run_time,
            'trigger': str(job.trigger),
        })
    
    return jobs


if __name__ == "__main__":
    """
    Run scheduler manually for testing.
    
    Usage:
        python -m core.jobs.scheduler
    """
    import asyncio
    
    logging.basicConfig(level=logging.INFO)
    
    print("🚀 Starting scheduler...")
    init_scheduler()
    
    print("\n📋 Registered jobs:")
    for job in list_jobs():
        print(f"  - {job['name']} (next run: {job['next_run_time']})")
    
    print("\n⏳ Scheduler running... Press Ctrl+C to stop")
    
    try:
        asyncio.get_event_loop().run_forever()
    except KeyboardInterrupt:
        print("\n\n🛑 Stopping scheduler...")
        shutdown_scheduler()
        print("✅ Done!")

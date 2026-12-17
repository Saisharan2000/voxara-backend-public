"""
Analytics Jobs Package

Scheduled jobs for analytics data aggregation and system monitoring.
Part of Track 10: Founder Analytics Dashboard
"""

from core.jobs.scheduler import init_scheduler, shutdown_scheduler
from core.jobs.analytics_aggregator import aggregate_daily_analytics
from core.jobs.cleanup_enhance_audio import cleanup_failed_enhance_audio
from core.jobs.feedback_monitor import check_high_severity_feedback

__all__ = [
    'init_scheduler',
    'shutdown_scheduler',
    'aggregate_daily_analytics',
    'cleanup_failed_enhance_audio',
    'check_high_severity_feedback',
]

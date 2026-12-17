"""
Abuse Detection Jobs (Protocol-Based Contracts).

Responsibilities:
- Grace period cycling detection
- Payment retry abuse detection
- Credit farming detection
- Bot/automation detection
- Upload spam detection

FROZEN DESIGN: See SLICE11_STEP5_DESIGN.md
Trigger: Hourly cron

NO LOGIC IMPLEMENTED YET.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, List, Protocol
from uuid import UUID
from api.jobs.contracts import (
    ReasonCode,
    StateTransitionEvent,
    JobExecutionContext,
    JobResult,
)


@dataclass(frozen=True)
class GraceCyclingInput:
    """Input for grace cycling detection."""
    user_id: UUID
    grace_history: List[datetime]  # Timestamps of past grace periods
    current_state: str


@dataclass(frozen=True)
class GraceCyclingResult:
    """Result of grace cycling detection."""
    user_id: UUID
    abuse_detected: bool
    grace_cycle_count: int
    time_window_days: int
    account_locked: bool
    reason: str
    timestamp: datetime


@dataclass(frozen=True)
class PaymentRetryInput:
    """Input for payment retry abuse detection."""
    user_id: UUID
    failed_payment_attempts: List[datetime]
    payment_method_changes: int


@dataclass(frozen=True)
class PaymentRetryResult:
    """Result of payment retry abuse detection."""
    user_id: UUID
    abuse_detected: bool
    retry_count: int
    suspicious_pattern: bool
    action_taken: str
    timestamp: datetime


@dataclass(frozen=True)
class BotDetectionInput:
    """Input for bot/automation detection."""
    user_id: UUID
    request_timestamps: List[datetime]  # Recent API call timestamps
    user_agent_patterns: List[str]
    ip_addresses: List[str]


@dataclass(frozen=True)
class BotDetectionResult:
    """Result of bot detection."""
    user_id: UUID
    bot_detected: bool
    confidence_score: float  # 0.0 to 1.0
    detection_reason: str
    account_locked: bool
    timestamp: datetime


@dataclass(frozen=True)
class UsagePatternInput:
    """Input for usage pattern analysis."""
    user_id: UUID
    daily_usage: List[int]  # Credits used per day
    session_durations: List[int]  # Minutes per session
    feature_usage: dict  # Feature → usage count


@dataclass(frozen=True)
class UsagePatternResult:
    """Result of usage pattern analysis."""
    user_id: UUID
    pattern_type: str  # "normal", "suspicious", "abuse"
    anomaly_score: float
    flags: List[str]
    action_recommended: str
    timestamp: datetime


@dataclass(frozen=True)
class AbuseScanJobResult(JobResult):
    """Result for abuse scan job run."""
    grace_cycling_detected: int
    payment_abuse_detected: int
    bot_detected: int
    accounts_locked: int


# ============================================================================
# JOB PROTOCOL (NO IMPLEMENTATION)
# ============================================================================


class AbuseScanJob(Protocol):
    """
    Protocol for abuse detection jobs.
    
    Responsibilities:
    - Grace period cycling detection (GRACE_ABUSE)
    - Payment retry abuse detection (PAYMENT_RETRY_ABUSE)
    - Bot usage detection (BOT_DETECTED)
    - Credit farming detection (FRAUD_DETECTED)
    
    Trigger: Hourly cron
    
    Idempotency: Safe to retry. LOCKED is terminal.
    Failure mode: Err on side of locking for high-confidence abuse.
    
    State mutations:
    - subscription_state: ANY → LOCKED (confirmed abuse)
    """
    
    def run(
        self,
        context: JobExecutionContext,
        batch_size: int = 100,
    ) -> AbuseScanJobResult:
        """
        Execute abuse detection scan.
        
        Process:
        1. Detect grace cycling patterns
        2. Detect payment retry abuse
        3. Detect bot usage
        4. Lock confirmed abusers
        5. Emit StateTransitionEvent for locks
        6. Return aggregate result
        
        Args:
            context: Job execution context (dry_run, timestamp, job_id)
            batch_size: Number of users to scan per batch
            
        Returns:
            AbuseScanJobResult with detection counts and audit trail
        """
        ...


class GraceCyclingDetector(Protocol):
    """Protocol for grace cycling detection."""
    
    def detect_grace_cycling(
        self,
        lookback_days: int = 90,
        max_grace_cycles: int = 2,
        dry_run: bool = False,
    ) -> List[GraceCyclingResult]:
        """
        Detect users cycling through grace periods.
        
        Pattern: Enter GRACE → Use product → Fail payment → Repeat
        
        Query users with multiple GRACE periods in time window.
        Lock accounts exceeding threshold.
        
        Emits: ReasonCode.GRACE_ABUSE
        """
        ...


class PaymentRetryAbuseDetector(Protocol):
    """Protocol for payment retry abuse detection."""
    
    def detect_payment_retry_abuse(
        self,
        lookback_days: int = 30,
        max_retries: int = 5,
        dry_run: bool = False,
    ) -> List[PaymentRetryResult]:
        """
        Detect repeated intentional payment failures.
        
        Pattern: Fail payment → Grace → Use → "Succeed" → Cancel → Repeat
        
        Track failed payment attempts.
        Detect rapid retry patterns.
        
        Emits: ReasonCode.PAYMENT_RETRY_ABUSE
        """
        ...


class BotDetector(Protocol):
    """Protocol for bot/automation detection."""
    
    def detect_bot_usage(
        self,
        sensitivity: str = "medium",
        dry_run: bool = False,
    ) -> List[BotDetectionResult]:
        """
        Detect automated/bot usage patterns.
        
        Signals: Uniform timing, scripted agents, high volume from single IP
        
        Analyze request patterns.
        Lock on high confidence.
        
        Emits: ReasonCode.BOT_DETECTED
        """
        ...


class UsagePatternAnalyzer(Protocol):
    """Protocol for usage pattern analysis."""
    
    def analyze_patterns(
        self,
        user_id: UUID,
        dry_run: bool = False,
    ) -> UsagePatternResult:
        """
        Analyze user usage for abuse indicators.
        
        Indicators: Usage spike before cancellation, credit farming, exploitation
        
        Score abuse likelihood.
        Recommend action (log/flag/lock).
        
        Emits: ReasonCode.FRAUD_DETECTED (if abuse confirmed)
        """
        ...

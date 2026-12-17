"""
Credit Reconciliation Jobs (Protocol-Based Contracts).

Responsibilities:
- Credit balance integrity checks
- Usage vs deduction verification
- Negative balance detection
- Credit leak detection
- Anomaly detection and lockout

FROZEN DESIGN: See SLICE11_STEP5_DESIGN.md
Trigger: Nightly cron (02:00 UTC)

NO LOGIC IMPLEMENTED YET.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, List, Protocol
from uuid import UUID
from api.entitlements.models import PlanId
from api.jobs.contracts import (
    ReasonCode,
    StateTransitionEvent,
    JobExecutionContext,
    JobResult,
)


@dataclass(frozen=True)
class CreditIntegrityInput:
    """Input for credit integrity check."""
    user_id: UUID
    current_balance: int
    period_start: datetime
    period_end: datetime


@dataclass(frozen=True)
class CreditIntegrityResult:
    """Result of credit integrity check."""
    user_id: UUID
    balance_valid: bool
    expected_balance: int
    actual_balance: int
    discrepancy: int
    usage_events_count: int
    deduction_events_count: int
    anomaly_detected: bool
    action_taken: Optional[str] = None


@dataclass(frozen=True)
class UsageAuditInput:
    """Input for usage audit."""
    user_id: UUID
    period_start: datetime
    period_end: datetime


@dataclass(frozen=True)
class UsageAuditResult:
    """Result of usage audit."""
    user_id: UUID
    total_usage_events: int
    total_credits_deducted: int
    total_credits_added: int
    net_change: int
    expected_balance: int
    actual_balance: int
    audit_passed: bool
    timestamp: datetime


@dataclass(frozen=True)
class AnomalyDetectionInput:
    """Input for credit anomaly detection."""
    user_id: UUID
    current_balance: int
    recent_usage_pattern: List[int]  # Last N usage amounts
    plan_monthly_credits: int


@dataclass(frozen=True)
class AnomalyDetectionResult:
    """Result of anomaly detection."""
    user_id: UUID
    anomaly_detected: bool
    anomaly_type: Optional[str]  # "negative_balance", "excessive_usage", "suspicious_pattern"
    severity: str  # "low", "medium", "high", "critical"
    account_locked: bool
    timestamp: datetime


@dataclass(frozen=True)
class CreditReconciliationJobResult(JobResult):
    """Result for credit reconciliation job run."""
    audits_completed: int
    anomalies_detected: int
    accounts_locked: int
    negative_balances_found: int


# ============================================================================
# JOB PROTOCOL (NO IMPLEMENTATION)
# ============================================================================


class CreditReconciliationJob(Protocol):
    """
    Protocol for credit reconciliation jobs.
    
    Responsibilities:
    - Credit balance integrity checks
    - Usage vs deduction verification
    - Negative balance detection (CREDIT_ANOMALY)
    - Credit leak detection
    
    Trigger: Nightly cron (02:00 UTC)
    
    Idempotency: Safe to retry. Verification only, LOCKED is terminal.
    Failure mode: Err on side of locking. Better safe than exploited.
    
    State mutations:
    - subscription_state: ANY → LOCKED (critical anomaly)
    """
    
    def run(
        self,
        context: JobExecutionContext,
        batch_size: int = 100,
    ) -> CreditReconciliationJobResult:
        """
        Execute credit reconciliation.
        
        Process:
        1. Audit all user credit balances
        2. Detect anomalies
        3. Lock accounts on critical issues
        4. Emit StateTransitionEvent for locks
        5. Return aggregate result
        
        Args:
            context: Job execution context (dry_run, timestamp, job_id)
            batch_size: Number of users to process per batch
            
        Returns:
            CreditReconciliationJobResult with counts and audit trail
        """
        ...


class CreditIntegrityVerifier(Protocol):
    """Protocol for credit balance verification."""
    
    def verify_integrity(
        self,
        user_id: UUID,
        period_days: int = 30,
        dry_run: bool = False,
    ) -> CreditIntegrityResult:
        """
        Verify credit balance matches usage_events.
        
        Sum all usage_events for period.
        Compare with current balance.
        Detect discrepancies.
        
        Emits: ReasonCode.CREDIT_ANOMALY (if mismatch)
        """
        ...


class AnomalyDetector(Protocol):
    """Protocol for credit anomaly detection."""
    
    def detect_anomalies(
        self,
        user_id: UUID,
        dry_run: bool = False,
    ) -> AnomalyDetectionResult:
        """
        Detect suspicious credit usage patterns.
        
        Anomaly types:
        - Negative balance (critical) → LOCK
        - Excessive usage (high) → alert
        - Rapid consumption (medium) → flag
        - Unusual patterns (low) → log
        
        Emits: ReasonCode.CREDIT_ANOMALY
        """
        ...


class NegativeBalanceReconciler(Protocol):
    """Protocol for negative balance handling."""
    
    def reconcile_negative_balances(
        self,
        dry_run: bool = False,
    ) -> List[CreditIntegrityResult]:
        """
        Find and fix negative credit balances.
        
        Query users with credits < 0.
        Lock accounts immediately (terminal state).
        Emit critical alert.
        
        Emits: ReasonCode.CREDIT_ANOMALY
        """
        ...

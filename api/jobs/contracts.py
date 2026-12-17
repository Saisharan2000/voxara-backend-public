"""
Slice 11 - Step 5: Job Contracts and Audit Models (FROZEN).

This module defines the shared contracts for all background jobs:
- ReasonCode taxonomy
- StateTransitionEvent audit model
- JobResult base contracts

NO LOGIC. CONTRACTS ONLY.
"""
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional, List, Dict, Any
from uuid import UUID
from api.entitlements.models import PlanId, SubscriptionState


class ReasonCode(str, Enum):
    """
    Mandatory reason code for every state mutation.
    
    Every state transition MUST emit one of these codes.
    No silent transitions allowed.
    """
    # Payment-related
    PAYMENT_FAILED = "PAYMENT_FAILED"
    PAYMENT_RECOVERED = "PAYMENT_RECOVERED"
    PAYMENT_RETRY_FAILED = "PAYMENT_RETRY_FAILED"
    
    # Time-based expiry
    TRIAL_EXPIRED = "TRIAL_EXPIRED"
    GRACE_EXPIRED = "GRACE_EXPIRED"
    SUBSCRIPTION_EXPIRED = "SUBSCRIPTION_EXPIRED"
    
    # Refills
    MONTHLY_REFILL = "MONTHLY_REFILL"
    BILLING_CYCLE_START = "BILLING_CYCLE_START"
    
    # Abuse & fraud
    GRACE_ABUSE = "GRACE_ABUSE"
    CHARGEBACK = "CHARGEBACK"
    FRAUD_DETECTED = "FRAUD_DETECTED"
    BOT_DETECTED = "BOT_DETECTED"
    CREDIT_ANOMALY = "CREDIT_ANOMALY"
    PAYMENT_RETRY_ABUSE = "PAYMENT_RETRY_ABUSE"
    
    # Admin actions
    MANUAL_ADMIN_ACTION = "MANUAL_ADMIN_ACTION"
    MANUAL_LOCK = "MANUAL_LOCK"
    MANUAL_UNLOCK = "MANUAL_UNLOCK"
    
    # User actions
    USER_CANCELED = "USER_CANCELED"
    USER_UPGRADED = "USER_UPGRADED"
    USER_DOWNGRADED = "USER_DOWNGRADED"
    
    # System reconciliation
    STRIPE_SYNC = "STRIPE_SYNC"
    CREDIT_RECONCILIATION = "CREDIT_RECONCILIATION"
    STATE_CORRECTION = "STATE_CORRECTION"


@dataclass(frozen=True)
class StateTransitionEvent:
    """
    Audit record for every state mutation.
    
    This is the append-only audit trail. Every mutation must create one.
    
    Required fields (FROZEN):
    - user_id: User affected
    - previous_state: Old subscription state
    - new_state: New subscription state
    - reason_code: Mandatory reason for transition
    - job_name: Which job performed the mutation
    - timestamp: When mutation occurred
    - actor: Who/what triggered it (job/webhook/system)
    - correlation_id: For distributed tracing
    """
    user_id: UUID
    previous_state: SubscriptionState
    new_state: SubscriptionState
    previous_plan: Optional[PlanId]
    new_plan: Optional[PlanId]
    reason_code: ReasonCode
    job_name: str
    timestamp: datetime
    actor: str  # "job", "webhook", "system", "admin"
    correlation_id: str
    metadata: Dict[str, Any]
    dry_run: bool = False


@dataclass(frozen=True)
class JobExecutionContext:
    """
    Execution context passed to every job run.
    
    Provides:
    - Dry run flag
    - Job ID for idempotency
    - Timestamp for determinism
    """
    job_id: str
    run_timestamp: datetime
    dry_run: bool = False
    retry_count: int = 0


@dataclass(frozen=True)
class JobResult:
    """
    Base result for all job executions.
    
    All job-specific results must extend this.
    
    Dead Letter Queue (DLQ) Rule:
    All job modules MUST expose JobResult.failures for DLQ processing.
    """
    job_name: str
    started_at: datetime
    completed_at: datetime
    success: bool
    dry_run: bool
    items_processed: int
    items_succeeded: int
    items_failed: int
    errors: List[str]
    failures: List['JobFailure']  # DLQ entries
    state_transitions: List[StateTransitionEvent]


@dataclass(frozen=True)
class JobFailure:
    """
    Failure details for individual job items.
    """
    item_id: str
    error_type: str
    error_message: str
    timestamp: datetime
    retryable: bool

"""
Billing Cycle Jobs - Time-based State Transitions.

Responsibilities:
- Monthly credit refills
- Trial expiry detection
- Grace period expiry detection
- Auto-downgrade on expiry

FROZEN DESIGN: All billing cycle jobs use orchestrator for state mutations.
Trigger: Daily cron (00:00 UTC)

FROZEN RULES:
- Jobs are idempotent
- Jobs use orchestrator for transitions
- Jobs emit events
- Jobs never mutate state directly
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional, List, Protocol
from uuid import UUID

from api.entitlements.models import PlanId, SubscriptionState
from api.jobs.contracts import (
    ReasonCode,
    StateTransitionEvent,
    JobExecutionContext,
    JobResult,
    JobFailure,
)
from api.jobs.orchestrator import StateTransitionOrchestrator


# =============================================================================
# Expire Trials Job
# =============================================================================

@dataclass(frozen=True)
class ExpireTrialsResult:
    """Result of expire trials job."""
    job_name: str
    started_at: datetime
    completed_at: datetime
    success: bool
    dry_run: bool
    items_processed: int
    items_succeeded: int
    items_failed: int
    errors: List[str]
    failures: List[JobFailure]
    state_transitions: List[StateTransitionEvent]


class ExpireTrialsJob:
    """
    Expire trial subscriptions that have reached their end date.
    
    FROZEN BEHAVIOR:
    - Runs daily
    - Finds all TRIAL users past trial end date
    - Transitions TRIAL → DOWNGRADED
    - Uses orchestrator (no direct mutations)
    - Idempotent (already downgraded users skipped)
    """
    
    TRIAL_DURATION_DAYS = 14
    
    def __init__(self, orchestrator: StateTransitionOrchestrator):
        self.orchestrator = orchestrator
    
    def execute(
        self,
        context: JobExecutionContext,
        user_store: any,  # Interface to get users in TRIAL state
    ) -> ExpireTrialsResult:
        """
        Execute trial expiry job.
        
        Args:
            context: Job execution context
            user_store: Interface to query users
        
        Returns:
            ExpireTrialsResult
        """
        started_at = context.run_timestamp
        errors = []
        failures = []
        state_transitions = []
        succeeded = 0
        failed = 0
        
        # Get all users in TRIAL state
        # V1: Use orchestrator's state store
        # Production: Query database for TRIAL users
        trial_users = self._get_trial_users(user_store)
        
        for user_id, user_state in trial_users:
            try:
                # Check if trial expired
                trial_started = user_state.get("trial_started_at")
                if not trial_started:
                    # No trial start date - skip
                    continue
                
                trial_end = trial_started + timedelta(days=self.TRIAL_DURATION_DAYS)
                
                if context.run_timestamp >= trial_end:
                    # Trial expired - downgrade
                    result = self.orchestrator.request_transition(
                        user_id=user_id,
                        target_state=SubscriptionState.DOWNGRADED,
                        reason_code=ReasonCode.TRIAL_EXPIRED,
                        actor="billing_cycle",
                        correlation_id=context.job_id,
                        dry_run=context.dry_run,
                    )
                    
                    if result.success:
                        succeeded += 1
                        # State transitions tracked by orchestrator
                    else:
                        failed += 1
                        failures.append(JobFailure(
                            item_id=str(user_id),
                            error_type="TRANSITION_FAILED",
                            error_message=result.error or "Unknown error",
                            timestamp=context.run_timestamp,
                            retryable=False,
                        ))
            
            except Exception as e:
                failed += 1
                errors.append(str(e))
                failures.append(JobFailure(
                    item_id=str(user_id),
                    error_type="EXCEPTION",
                    error_message=str(e),
                    timestamp=context.run_timestamp,
                    retryable=True,
                ))
        
        completed_at = datetime.utcnow()
        
        return ExpireTrialsResult(
            job_name="expire_trials",
            started_at=started_at,
            completed_at=completed_at,
            success=(failed == 0),
            dry_run=context.dry_run,
            items_processed=len(trial_users),
            items_succeeded=succeeded,
            items_failed=failed,
            errors=errors,
            failures=failures,
            state_transitions=state_transitions,
        )
    
    def _get_trial_users(self, user_store: any) -> List[tuple[UUID, dict]]:
        """Get all users in TRIAL state."""
        # V1: Access orchestrator's state store
        if hasattr(user_store, '_user_states'):
            return [
                (user_id, state)
                for user_id, state in user_store._user_states.items()
                if state.get("subscription_state") == SubscriptionState.TRIAL
            ]
        return []


# =============================================================================
# Expire Grace Periods Job
# =============================================================================

@dataclass(frozen=True)
class ExpireGraceResult:
    """Result of expire grace job."""
    job_name: str
    started_at: datetime
    completed_at: datetime
    success: bool
    dry_run: bool
    items_processed: int
    items_succeeded: int
    items_failed: int
    errors: List[str]
    failures: List[JobFailure]
    state_transitions: List[StateTransitionEvent]


class ExpireGraceJob:
    """
    Expire grace periods that have exceeded 7 days.
    
    FROZEN BEHAVIOR:
    - Runs daily
    - Finds all GRACE users past 7 days
    - Transitions GRACE → DOWNGRADED
    - Uses orchestrator (no direct mutations)
    - Validates grace_started_at exists
    """
    
    GRACE_PERIOD_DAYS = 7
    
    def __init__(self, orchestrator: StateTransitionOrchestrator):
        self.orchestrator = orchestrator
    
    def execute(
        self,
        context: JobExecutionContext,
        user_store: any,
    ) -> ExpireGraceResult:
        """
        Execute grace expiry job.
        
        Args:
            context: Job execution context
            user_store: Interface to query users
        
        Returns:
            ExpireGraceResult
        """
        started_at = context.run_timestamp
        errors = []
        failures = []
        state_transitions = []
        succeeded = 0
        failed = 0
        
        # Get all users in GRACE state
        grace_users = self._get_grace_users(user_store)
        
        for user_id, user_state in grace_users:
            try:
                grace_started = user_state.get("grace_started_at")
                
                if not grace_started:
                    # Missing grace_started_at - cannot process
                    failed += 1
                    failures.append(JobFailure(
                        item_id=str(user_id),
                        error_type="MISSING_TIMESTAMP",
                        error_message="grace_started_at is missing",
                        timestamp=context.run_timestamp,
                        retryable=False,
                    ))
                    continue
                
                grace_end = grace_started + timedelta(days=self.GRACE_PERIOD_DAYS)
                
                if context.run_timestamp >= grace_end:
                    # Grace expired - downgrade
                    result = self.orchestrator.request_transition(
                        user_id=user_id,
                        target_state=SubscriptionState.DOWNGRADED,
                        reason_code=ReasonCode.GRACE_EXPIRED,
                        actor="billing_cycle",
                        correlation_id=context.job_id,
                        metadata={"grace_started_at": grace_started.isoformat()},
                        dry_run=context.dry_run,
                    )
                    
                    if result.success:
                        succeeded += 1
                    else:
                        failed += 1
                        failures.append(JobFailure(
                            item_id=str(user_id),
                            error_type="TRANSITION_FAILED",
                            error_message=result.error or "Unknown error",
                            timestamp=context.run_timestamp,
                            retryable=False,
                        ))
            
            except Exception as e:
                failed += 1
                errors.append(str(e))
                failures.append(JobFailure(
                    item_id=str(user_id),
                    error_type="EXCEPTION",
                    error_message=str(e),
                    timestamp=context.run_timestamp,
                    retryable=True,
                ))
        
        completed_at = datetime.utcnow()
        
        return ExpireGraceResult(
            job_name="expire_grace",
            started_at=started_at,
            completed_at=completed_at,
            success=(failed == 0),
            dry_run=context.dry_run,
            items_processed=len(grace_users),
            items_succeeded=succeeded,
            items_failed=failed,
            errors=errors,
            failures=failures,
            state_transitions=state_transitions,
        )
    
    def _get_grace_users(self, user_store: any) -> List[tuple[UUID, dict]]:
        """Get all users in GRACE state."""
        if hasattr(user_store, '_user_states'):
            return [
                (user_id, state)
                for user_id, state in user_store._user_states.items()
                if state.get("subscription_state") == SubscriptionState.GRACE
            ]
        return []


# =============================================================================
# Monthly Credit Refill Job
# =============================================================================

@dataclass(frozen=True)
class MonthlyRefillResult:
    """Result of monthly credit refill job."""
    job_name: str
    started_at: datetime
    completed_at: datetime
    success: bool
    dry_run: bool
    items_processed: int
    items_succeeded: int
    items_failed: int
    errors: List[str]
    failures: List[JobFailure]
    state_transitions: List[StateTransitionEvent] = field(default_factory=list)
    total_credits_refilled: int = 0


class MonthlyRefillJob:
    """
    Refill monthly credits for all active paid plans.
    
    FROZEN BEHAVIOR:
    - Runs monthly (1st of month, 00:00 UTC)
    - Refills credits for ACTIVE subscriptions
    - Credit amount based on plan_id
    - Idempotent (check last_refill_date)
    - Does NOT use orchestrator (credit refill is not state transition)
    
    NOTE: This job does NOT mutate subscription_state.
    It only updates credits (not frozen by orchestrator).
    """
    
    PLAN_CREDITS = {
        PlanId.FREE: 240,             # 240 credits/month (~20 min STT)
        PlanId.STUDENT: 2745,         # 2745 credits/month (~229 min STT)
        PlanId.PROFESSIONAL: 5796,    # 5796 credits/month (~483 min STT)
        PlanId.POWER: 23232,          # 23232 credits/month (~1936 min STT)
    }
    
    def __init__(self, credit_store: any):
        """
        Initialize refill job.
        
        Args:
            credit_store: Interface to read/write credits (not orchestrator)
        """
        self.credit_store = credit_store
    
    def execute(
        self,
        context: JobExecutionContext,
        user_store: any,
    ) -> MonthlyRefillResult:
        """
        Execute monthly credit refill.
        
        Args:
            context: Job execution context
            user_store: Interface to query users
        
        Returns:
            MonthlyRefillResult
        """
        started_at = context.run_timestamp
        errors = []
        failures = []
        succeeded = 0
        failed = 0
        total_refilled = 0
        
        # Get all ACTIVE users
        active_users = self._get_active_users(user_store)
        
        for user_id, user_state in active_users:
            try:
                plan_id = user_state.get("plan_id", PlanId.FREE)
                last_refill = user_state.get("last_refill_date")
                
                # Check if refill is due
                if last_refill:
                    next_refill = last_refill + timedelta(days=30)
                    if context.run_timestamp < next_refill:
                        # Not yet due
                        continue
                
                # Get credit amount for plan
                credits = self.PLAN_CREDITS.get(plan_id, 0)
                
                if credits > 0 and not context.dry_run:
                    # Refill credits
                    # V1: This is a placeholder
                    # Production: Update credits table
                    total_refilled += credits
                
                succeeded += 1
            
            except Exception as e:
                failed += 1
                errors.append(str(e))
                failures.append(JobFailure(
                    item_id=str(user_id),
                    error_type="EXCEPTION",
                    error_message=str(e),
                    timestamp=context.run_timestamp,
                    retryable=True,
                ))
        
        completed_at = datetime.utcnow()
        
        return MonthlyRefillResult(
            job_name="monthly_refill",
            started_at=started_at,
            completed_at=completed_at,
            success=(failed == 0),
            dry_run=context.dry_run,
            items_processed=len(active_users),
            items_succeeded=succeeded,
            items_failed=failed,
            errors=errors,
            failures=failures,
            total_credits_refilled=total_refilled,
        )
    
    def _get_active_users(self, user_store: any) -> List[tuple[UUID, dict]]:
        """Get all users in ACTIVE state."""
        if hasattr(user_store, '_user_states'):
            return [
                (user_id, state)
                for user_id, state in user_store._user_states.items()
                if state.get("subscription_state") == SubscriptionState.ACTIVE
            ]
        return []
    """Input for grace period expiry check."""
    user_id: UUID
    grace_started_at: datetime
    grace_duration_days: int
    current_state: SubscriptionState


@dataclass(frozen=True)
class GraceExpiryResult:
    """Result of grace expiry check."""
    user_id: UUID
    grace_expired: bool
    new_state: SubscriptionState
    action_taken: str
    timestamp: datetime


@dataclass(frozen=True)
class TrialExpiryInput:
    """Input for trial expiry check."""
    user_id: UUID
    trial_started_at: datetime
    trial_duration_days: int
    current_state: SubscriptionState


@dataclass(frozen=True)
class TrialExpiryResult:
    """Result of trial expiry check."""
    user_id: UUID
    trial_expired: bool
    new_state: SubscriptionState
    downgraded: bool
    timestamp: datetime


@dataclass(frozen=True)
class BillingCycleJobResult(JobResult):
    """Result for billing cycle job run."""
    refills_completed: int
    grace_expiries: int
    trial_expiries: int


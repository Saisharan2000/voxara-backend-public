"""
Tests for Billing Cycle Jobs.

Tests expire_trials, expire_grace, and monthly_refill jobs.

NOTE: billing_cycle.py deleted in Phase 0 zombie cleanup (test-only callers, zero production use).
      Marked xfail until module is restored or tests are removed.
"""
import pytest

pytestmark = pytest.mark.xfail(reason="billing_cycle.py removed in Phase 0 zombie cleanup", strict=False)
from datetime import datetime, timedelta
from uuid import uuid4

from api.entitlements.models import SubscriptionState, PlanId
from api.jobs.contracts import ReasonCode, JobExecutionContext
from api.jobs.billing_cycle import (
    ExpireTrialsJob,
    ExpireGraceJob,
    MonthlyRefillJob,
)
from api.jobs.orchestrator import create_orchestrator


class TestExpireTrialsJob:
    """Test trial expiry job."""
    
    def test_expire_trial_success(self):
        """Test that expired trials are downgraded."""
        orchestrator = create_orchestrator()
        job = ExpireTrialsJob(orchestrator)
        
        # Create trial user with expired trial
        user_id = uuid4()
        trial_started = datetime.utcnow() - timedelta(days=15)  # 15 days ago
        
        orchestrator.state_mutator.mutate_state(
            user_id=user_id,
            new_state=SubscriptionState.TRIAL,
        )
        orchestrator.state_mutator._user_states[user_id]["trial_started_at"] = trial_started
        
        # Execute job
        context = JobExecutionContext(
            job_id="test_job_1",
            run_timestamp=datetime.utcnow(),
            dry_run=False,
        )
        
        result = job.execute(
            context=context,
            user_store=orchestrator.state_mutator,
        )
        
        assert result.success is True
        assert result.items_processed == 1
        assert result.items_succeeded == 1
        assert result.items_failed == 0
        
        # Verify state changed
        state = orchestrator.get_user_state(user_id)
        assert state["subscription_state"] == SubscriptionState.DOWNGRADED
    
    def test_active_trial_not_expired(self):
        """Test that active trials are not expired."""
        orchestrator = create_orchestrator()
        job = ExpireTrialsJob(orchestrator)
        
        # Create trial user with active trial
        user_id = uuid4()
        trial_started = datetime.utcnow() - timedelta(days=7)  # 7 days ago
        
        orchestrator.state_mutator.mutate_state(
            user_id=user_id,
            new_state=SubscriptionState.TRIAL,
        )
        orchestrator.state_mutator._user_states[user_id]["trial_started_at"] = trial_started
        
        # Execute job
        context = JobExecutionContext(
            job_id="test_job_2",
            run_timestamp=datetime.utcnow(),
            dry_run=False,
        )
        
        result = job.execute(
            context=context,
            user_store=orchestrator.state_mutator,
        )
        
        assert result.items_processed == 1
        assert result.items_succeeded == 0  # Nothing to do
        
        # Verify state unchanged
        state = orchestrator.get_user_state(user_id)
        assert state["subscription_state"] == SubscriptionState.TRIAL
    
    def test_dry_run_no_mutation(self):
        """Test that dry-run doesn't mutate state."""
        orchestrator = create_orchestrator()
        job = ExpireTrialsJob(orchestrator)
        
        user_id = uuid4()
        trial_started = datetime.utcnow() - timedelta(days=15)
        
        orchestrator.state_mutator.mutate_state(
            user_id=user_id,
            new_state=SubscriptionState.TRIAL,
        )
        orchestrator.state_mutator._user_states[user_id]["trial_started_at"] = trial_started
        
        # Dry-run
        context = JobExecutionContext(
            job_id="test_job_3",
            run_timestamp=datetime.utcnow(),
            dry_run=True,
        )
        
        result = job.execute(
            context=context,
            user_store=orchestrator.state_mutator,
        )
        
        assert result.success is True
        assert result.dry_run is True
        
        # Verify state unchanged
        state = orchestrator.get_user_state(user_id)
        assert state["subscription_state"] == SubscriptionState.TRIAL


class TestExpireGraceJob:
    """Test grace expiry job."""
    
    def test_expire_grace_success(self):
        """Test that expired grace periods are downgraded."""
        orchestrator = create_orchestrator()
        job = ExpireGraceJob(orchestrator)
        
        # Create grace user with expired grace period
        user_id = uuid4()
        grace_started = datetime.utcnow() - timedelta(days=8)  # 8 days ago
        
        orchestrator.state_mutator.mutate_state(
            user_id=user_id,
            new_state=SubscriptionState.GRACE,
            grace_started_at=grace_started,
        )
        
        # Execute job
        context = JobExecutionContext(
            job_id="test_job_4",
            run_timestamp=datetime.utcnow(),
            dry_run=False,
        )
        
        result = job.execute(
            context=context,
            user_store=orchestrator.state_mutator,
        )
        
        assert result.success is True
        assert result.items_processed == 1
        assert result.items_succeeded == 1
        assert result.items_failed == 0
        
        # Verify state changed
        state = orchestrator.get_user_state(user_id)
        assert state["subscription_state"] == SubscriptionState.DOWNGRADED
    
    def test_active_grace_not_expired(self):
        """Test that active grace periods are not expired."""
        orchestrator = create_orchestrator()
        job = ExpireGraceJob(orchestrator)
        
        # Create grace user with active grace period
        user_id = uuid4()
        grace_started = datetime.utcnow() - timedelta(days=3)  # 3 days ago
        
        orchestrator.state_mutator.mutate_state(
            user_id=user_id,
            new_state=SubscriptionState.GRACE,
            grace_started_at=grace_started,
        )
        
        # Execute job
        context = JobExecutionContext(
            job_id="test_job_5",
            run_timestamp=datetime.utcnow(),
            dry_run=False,
        )
        
        result = job.execute(
            context=context,
            user_store=orchestrator.state_mutator,
        )
        
        assert result.items_processed == 1
        assert result.items_succeeded == 0  # Nothing to do
        
        # Verify state unchanged
        state = orchestrator.get_user_state(user_id)
        assert state["subscription_state"] == SubscriptionState.GRACE
    
    def test_missing_grace_timestamp_fails(self):
        """Test that missing grace_started_at causes failure."""
        orchestrator = create_orchestrator()
        job = ExpireGraceJob(orchestrator)
        
        # Create grace user WITHOUT grace_started_at
        user_id = uuid4()
        orchestrator.state_mutator.mutate_state(
            user_id=user_id,
            new_state=SubscriptionState.GRACE,
        )
        # Manually remove grace_started_at
        orchestrator.state_mutator._user_states[user_id]["grace_started_at"] = None
        
        # Execute job
        context = JobExecutionContext(
            job_id="test_job_6",
            run_timestamp=datetime.utcnow(),
            dry_run=False,
        )
        
        result = job.execute(
            context=context,
            user_store=orchestrator.state_mutator,
        )
        
        assert result.success is False
        assert result.items_failed == 1
        assert len(result.failures) == 1
        assert result.failures[0].error_type == "MISSING_TIMESTAMP"


class TestMonthlyRefillJob:
    """Test monthly credit refill job."""
    
    def test_refill_active_users(self):
        """Test that active users get credit refills."""
        orchestrator = create_orchestrator()
        credit_store = None  # Placeholder
        job = MonthlyRefillJob(credit_store)
        
        # Create active user
        user_id = uuid4()
        orchestrator.state_mutator.mutate_state(
            user_id=user_id,
            new_state=SubscriptionState.ACTIVE,
            new_plan=PlanId.PROFESSIONAL,
        )
        
        # Execute job
        context = JobExecutionContext(
            job_id="test_job_7",
            run_timestamp=datetime.utcnow(),
            dry_run=False,
        )
        
        result = job.execute(
            context=context,
            user_store=orchestrator.state_mutator,
        )
        
        assert result.success is True
        assert result.items_processed == 1
        assert result.items_succeeded == 1
        assert result.total_credits_refilled == 5796  # PROFESSIONAL plan (Track 22 V2: 12 credits/min × 483 min/mo)
    
    def test_skip_non_active_users(self):
        """Test that non-active users don't get refills."""
        orchestrator = create_orchestrator()
        credit_store = None
        job = MonthlyRefillJob(credit_store)
        
        # Create trial user
        user_id = uuid4()
        orchestrator.state_mutator.mutate_state(
            user_id=user_id,
            new_state=SubscriptionState.TRIAL,
        )
        
        # Execute job
        context = JobExecutionContext(
            job_id="test_job_8",
            run_timestamp=datetime.utcnow(),
            dry_run=False,
        )
        
        result = job.execute(
            context=context,
            user_store=orchestrator.state_mutator,
        )
        
        assert result.items_processed == 0  # No active users
        assert result.total_credits_refilled == 0
    
    def test_dry_run_no_refill(self):
        """Test that dry-run doesn't refill credits."""
        orchestrator = create_orchestrator()
        credit_store = None
        job = MonthlyRefillJob(credit_store)
        
        user_id = uuid4()
        orchestrator.state_mutator.mutate_state(
            user_id=user_id,
            new_state=SubscriptionState.ACTIVE,
            new_plan=PlanId.STUDENT,
        )
        
        # Dry-run
        context = JobExecutionContext(
            job_id="test_job_9",
            run_timestamp=datetime.utcnow(),
            dry_run=True,
        )
        
        result = job.execute(
            context=context,
            user_store=orchestrator.state_mutator,
        )
        
        assert result.success is True
        assert result.dry_run is True
        assert result.total_credits_refilled == 0  # No actual refill

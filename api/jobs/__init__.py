"""
Slice 11 - Step 5: Background Job Enforcement (Protocol-Based).

This package defines all background jobs for time-based and asynchronous enforcement.

FROZEN DESIGN: See SLICE11_STEP5_DESIGN.md

Public exports:
- Job protocols (BillingCycleJob, StripeSyncJob, etc.)
- Shared contracts (ReasonCode, StateTransitionEvent, JobResult)
- Job implementations (when authorized)
"""
from api.jobs.contracts import (
    ReasonCode,
    StateTransitionEvent,
    JobExecutionContext,
    JobResult,
    JobFailure,
)

__all__ = [
    "ReasonCode",
    "StateTransitionEvent",
    "JobExecutionContext",
    "JobResult",
    "JobFailure",
]

# Slice 11 — Step 5: Background Job Enforcement (Cloud-Native)

## Status

🔒 **FROZEN** — This design is immutable and authoritative.

**Design Phase:** COMPLETE  
**Contract Phase:** COMPLETE  
**Implementation Phase:** NOT AUTHORIZED  
**Freeze Date:** January 10, 2026

This document defines the contracts for Slice 11 — Step 5, responsible for all background, time-based, and reconciliation-driven enforcement of subscription state, credits, abuse prevention, and account safety.

No business logic outside this slice may mutate billing-critical state.

## Purpose

Slice 11 — Step 5 is the **monetization safety layer** of the system. It exists to:

- Prevent abuse of grace periods
- Enforce subscription state transitions
- Synchronize with Stripe
- Perform monthly refills
- Expire trials
- Lock fraudulent or abusive accounts
- Invalidate sessions on entitlement changes
- Maintain financial correctness

**This slice is the only place where billing-related state transitions may occur.**

## Architecture Choice: Cloud-Native (Locked)

This slice will be implemented using:

| Functionality | Mechanism |
|--------------|-----------|
| Stripe updates | Webhooks |
| Periodic jobs | Supabase Edge Functions |
| Scheduling | Supabase Cron / External scheduler |
| Idempotency | Job-level guards |
| Retries | Stateless re-execution |
| Logging | Append-only audit tables |

**Explicitly excluded:**
- ❌ Celery
- ❌ Redis
- ❌ Background worker servers
- ❌ Stateful schedulers
- ❌ Long-running daemons

## Mutation Authority (CRITICAL)

**Only this slice is allowed to mutate the following fields:**

| Field | Allowed Writer |
|-------|----------------|
| `subscription_state` | Step 5 only |
| `plan_id` | Step 5 only |
| `grace_started_at` | Step 5 only |
| `locked_at` | Step 5 only |
| `downgraded_at` | Step 5 only |

**All other slices have read-only access to these fields.**

### DB Enforcement (MANDATORY)

This must be enforced via:

- ✅ DB function wrappers
- ✅ RLS write guards
- ✅ Restricted service role usage

**No other slice may update these columns.**

Violation of this rule is a **critical architecture breach**.

## Job Types

Slice 11 Step 5 is composed of the following jobs:

### 1. BillingCycleJob

**Responsible for time-based state transitions.**

Responsibilities:
- Monthly credit refill
- Trial expiry → DOWNGRADED
- Grace expiry → DOWNGRADED
- Plan renewal checks

### 2. StripeSyncJob

**Responsible for external payment reconciliation.**

Responsibilities:
- Webhook processing
- Payment success → ACTIVE
- Payment failure → GRACE / PAST_DUE
- Chargebacks → LOCKED
- Subscription cancellation → CANCELED

### 3. CreditReconciliationJob

**Responsible for financial integrity.**

Responsibilities:
- Prevent negative balances
- Verify usage vs deductions
- Detect anomalies
- Lock on mismatch

### 4. AbuseScanJob

**Responsible for pattern-based abuse detection.**

Responsibilities:
- Grace cycling detection
- Payment retry abuse
- Bot usage
- Credit farming
- Upload spam

### 5. SessionInvalidationJob

**Responsible for live system safety.**

Responsibilities:
- Kill active sessions after downgrade
- Evict WebSocket connections
- Force entitlement refresh
- Clear caches

## Job Contract Pattern

Each job must conform to this contract:

```python
class Job(Protocol):
    def run(self, *, dry_run: bool = False) -> JobResult: ...
```

### Properties

| Property | Requirement |
|----------|-------------|
| Stateless | Yes |
| Idempotent | Yes |
| Deterministic | Yes |
| Retry-safe | Yes |
| Side-effect isolated | Yes |

## State Transition Matrix (LOCKED)

### Legal Transitions

| From | To | Reason |
|------|-----|--------|
| ACTIVE | GRACE | Payment failed |
| GRACE | ACTIVE | Payment recovered |
| GRACE | DOWNGRADED | Grace expired |
| TRIAL | DOWNGRADED | Trial expired |
| ANY | LOCKED | Abuse/fraud |
| ACTIVE | CANCELED | User canceled |
| PAST_DUE | GRACE | Retry window |
| DOWNGRADED | ACTIVE | Payment succeeded |

**All other transitions are illegal and MUST raise error.**

## Reason Codes (Mandatory)

Every mutation must emit a **ReasonCode**:

Examples:
- `PAYMENT_FAILED`
- `PAYMENT_RECOVERED`
- `TRIAL_EXPIRED`
- `GRACE_EXPIRED`
- `GRACE_ABUSE`
- `CHARGEBACK`
- `FRAUD_DETECTED`
- `REFILL`
- `MANUAL_ADMIN_ACTION`

**No silent transitions are allowed.**

## Audit Requirements

Every mutation must record:

- `user_id`
- `previous_state` (old_state)
- `new_state`
- `plan_id`
- `reason_code`
- `job_name`
- `timestamp`
- `actor` (job/webhook/system)
- `correlation_id`
- `metadata` (JSON)

**Audit logs must be append-only.**

### Audit Trail Rules (LOCKED)

Every state mutation MUST emit:

```python
StateTransitionEvent
```

No silent transitions allowed.

## Safety Invariants (LOCKED)

Step 5 MUST:

- ✅ Be idempotent
- ✅ Be deterministic
- ✅ Be side-effect isolated
- ✅ Never crash entire batch
- ✅ Never block user requests
- ✅ Never leak domain logic
- ✅ Never depend on frontend

These invariants must never be violated:

- ✅ No silent downgrades
- ✅ No silent locks
- ✅ No silent refills
- ✅ No silent abuse flags
- ✅ No silent state transitions
- ✅ No cross-slice mutation
- ✅ No implicit privilege changes

## Enforcement Boundaries

| Layer | May Mutate State? |
|-------|-------------------|
| Slice 7 (REST) | ❌ |
| Slice 8 (WebSocket) | ❌ |
| Slice 10 (Resolver) | ❌ |
| Slice 11 Step 5 | ✅ |
| Frontend | ❌ |
| Stripe | ❌ |

## Failure Handling

If a job fails:

- ✅ No partial writes
- ✅ No silent retry
- ✅ No state corruption
- ✅ Failure logged
- ✅ Retry safe

## Orchestration

### Trigger Types (LOCKED)

Step 5 jobs can be triggered by exactly three mechanisms:

| Trigger Type | Description | Examples |
|--------------|-------------|----------|
| Time-based | Cron / scheduler | Monthly refill, grace expiry |
| Event-based | Webhooks | Stripe payment update |
| Integrity-based | Reconciliation scans | Negative credits, abuse detection |

### Job Triggers

| Job | Trigger | Frequency |
|-----|---------|-----------|
| BillingCycleJob | Time-based | Daily cron (00:00 UTC) |
| StripeSyncJob | Event-based | Stripe webhooks (real-time) |
| CreditReconciliationJob | Integrity-based | Nightly (02:00 UTC) |
| AbuseScanJob | Integrity-based | Hourly |
| SessionInvalidationJob | Event-based | On state change |

### Required Orchestrator Properties

Any scheduler used (Supabase Edge, Cloud Scheduler, Celery, etc.) must guarantee:

- ✅ At-least-once execution
- ✅ Idempotent handlers
- ✅ Distributed-safe retries
- ✅ Job deduplication
- ✅ Poison job isolation

### Retry Rules (FROZEN)

| Condition | Behavior |
|-----------|----------|
| Transient failure | Retry with exponential backoff |
| Permanent failure | Emit failure event, do not retry |
| Partial failure | Continue other items |
| JStripe Boundary Contract (LOCKED)

Stripe integration must NOT:

- ❌ Change entitlements
- ❌ Enforce business logic
- ❌ Touch core slices
- ❌ Bypass Step 5

Stripe is only allowed to:

- ✅ Emit payment facts
- ✅ Notify state deltas
- ✅ Trigger reconciliation

## Session Invalidation Rules (LOCKED)

When entitlements degrade:

| Event | Action |
|-------|--------|
| ACTIVE → GRACE | Throttle only |
| GRACE → DOWNGRADED | Kill edit sessions |
| ANY → LOCKED | Kill ALL sessions |
| PLAN change | Force refresh |

## Cross-Slice Boundaries (LOCKED)

### Step 5 May Call:

- ✅ Slice 10 (read only)
- ✅ Persistence layer
- ✅ Stripe API (via adapter)

### Step 5 May NOT Call:

- ❌ Slice 1–6 (domain logic)
- ❌ Transcript logic
- ❌ Audio logic
- ❌ Domain services
- ❌ Core imports
- ❌ Frontend

## What This Slice Must NOT Do

- ❌ No Stripe API calls (handled by adapter)
- ❌ No UI logic
- ❌ No business logic
- ❌ No domain mutation
- ❌ No websocket logic
- ❌ No directult.failed: List[JobFailure]
```

This becomes the DLQ.
Scope

### We Are Freezing:

- ✅ Contracts
- ✅ State transition matrix
- ✅ Protocols
- ✅ Orchestration semantics
- ✅ Authority model
- ✅ Safety rules
- ✅ Retry behavior
- ✅ DLQ rules
- ✅ Audit requirements
- ✅ Cross-slice boundaries

### We Are NOT Freezing:

- Implementation language (Python is current but not locked)
- Job scheduler choice (Cloud scheduler, APScheduler, Celery all valid)
- Infrastructure vendor (Supabase, AWS, GCP all valid)

## Implementation Phases

1. ✅ **Skeleton** — Module structure, docstrings (COMPLETE)
2. ✅ **Contracts** — Protocol definitions, dataclasses (COMPLETE)
3. ⏳ **Logic** — Business rules (NOT AUTHORIZED)
4. ⏳ **Tests** — Unit + integration (NOT AUTHORIZED)
5. ⏳ **Freeze** — Lock implementation (NOT AUTHORIZED)

## Freeze Declaration

🔒 **SLICE 11 — STEP 5: APPROVED & FROZEN**

This design is **immutable** and **authoritative**.

All code must follow it. Deviations require explicit re-design. No shortcuts.

No architectural changes allowed beyond this point.

---

**Last Updated:** January 10, 2026  
**Status:** 🔒 FROZEN — Design Complete, Implementation Phase 3 Awaiting Authorization  
**Design Authority:** GPT Architecture Review  
**Implementation Status:** Contracts frozen, logic not yet implement
1. ✅ **Skeleton** — Module structure, docstrings (COMPLETE)
2. 🔄 **Contracts** — Protocol definitions, dataclasses (IN PROGRESS)
3. ⏳ **Logic** — Business rules (NOT AUTHORIZED)
4. ⏳ **Tests** — Unit + integration (NOT AUTHORIZED)
5. ⏳ **Freeze** — Lock implementation (NOT AUTHORIZED)

---

**Last Updated:** January 10, 2026  
**Status:** FROZEN — Implementation Phase 2 Authorized

# SLICE 11 STEP 5: Background Jobs & State Authority - FROZEN SPECIFICATION

**Status**: 🔒 FROZEN  
**Date Frozen**: 2026-01-16  
**Test Coverage**: 29/29 tests passing  
**Implementation**: Complete

---

## Overview

Slice 11 Step 5 implements the **billing infrastructure** for the voice notes AI knowledge assistant. This slice establishes the **single source of truth** for subscription state mutations and enforces **strict authority boundaries** to prevent billing bugs and fraud.

### Core Principle

**ONLY Step 5 may mutate subscription state.**

All state transitions (TRIAL → ACTIVE, GRACE → DOWNGRADED, etc.) MUST go through the `StateTransitionOrchestrator`. No direct mutations allowed.

---

## Architecture

### 5-Phase Design

1. **Phase 1: Orchestrator** ([orchestrator.py](../api/jobs/orchestrator.py))
   - Central nervous system for all state mutations
   - StateMutator: ONLY component that writes subscription_state, plan_id, grace_started_at, locked_at, downgraded_at
   - Coordinates validator → events → mutations → side effects

2. **Phase 2: Transition Validator** ([transition_validator.py](../api/jobs/transition_validator.py))
   - Legal system: frozen transition matrix
   - Actor authority: which actors can request which transitions
   - Reason code validation
   - Precondition checking (e.g., grace expiry requires grace_started_at)

3. **Phase 3: Event Emission** ([events.py](../api/jobs/events.py))
   - Append-only audit trail
   - Every mutation emits events
   - Replayable, correlated, immutable
   - 7 event types: TransitionApproved, TransitionExecuted, ValidationRejected, Side Effects...

4. **Phase 4: Side Effects** ([side_effects.py](../api/jobs/side_effects.py))
   - Declarative async execution
   - 5 executors: InvalidateSessions, EvictWebSockets, RefreshEntitlements, ClearCache, RevokeAPITokens
   - Isolated failures (one fail ≠ all fail)
   - Retry logic (max 3 attempts)

5. **Phase 5: Background Jobs** (Multiple files)
   - Billing cycle jobs ([billing_cycle.py](../api/jobs/billing_cycle.py))
   - Stripe sync jobs ([stripe_sync.py](../api/jobs/stripe_sync.py))
   - Credit integrity jobs ([credit_reconcile.py](../api/jobs/credit_reconcile.py))
   - Abuse detection jobs ([abuse_scan.py](../api/jobs/abuse_scan.py))

---

## Legal Transition Matrix (FROZEN)

```
ACTIVE      → GRACE, DOWNGRADED, LOCKED, CANCELED
TRIAL       → ACTIVE, GRACE, DOWNGRADED, LOCKED
GRACE       → ACTIVE, DOWNGRADED, LOCKED
PAST_DUE    → ACTIVE, LOCKED
DOWNGRADED  → ACTIVE, LOCKED
LOCKED      → ACTIVE (admin unlock only)
CANCELED    → (terminal state)
```

### Rationale

- **ACTIVE → GRACE**: Payment failure (7-day grace period)
- **TRIAL → DOWNGRADED**: Trial expired (14 days)
- **GRACE → DOWNGRADED**: Grace expired (7 days)
- **ANY → LOCKED**: Abuse detected, fraud, negative balance
- **LOCKED → ACTIVE**: Admin review + unlock
- **CANCELED**: User requested cancellation (irreversible)

---

## Actor Authority (FROZEN)

| Actor | Allowed Transitions |
|-------|-------------------|
| `STRIPE_WEBHOOK` | Report billing facts: ACTIVE↔GRACE, TRIAL→ACTIVE |
| `BILLING_CYCLE` | Time-based: TRIAL→DOWNGRADED, GRACE→DOWNGRADED |
| `ABUSE_SCAN` | Lock abusers: ANY→LOCKED |
| `CREDIT_RECONCILE` | Lock on integrity violations: ANY→LOCKED |
| `ADMIN` | All transitions (manual overrides) |
| `SYSTEM` | Reconciliation, recovery |

### Key Rules

- **Stripe** can REPORT billing facts, but CANNOT lock/cancel accounts
- **Billing cycle** handles automated expiries
- **Abuse/Credit** can only lock (unlock requires admin)
- **Admin** can override any transition (with reason)

---

## Reason Codes (FROZEN)

Every state transition MUST have a ReasonCode:

```python
PAYMENT_FAILED           # ACTIVE → GRACE
PAYMENT_RECEIVED         # GRACE → ACTIVE
TRIAL_EXPIRED            # TRIAL → DOWNGRADED (14 days)
GRACE_EXPIRED            # GRACE → DOWNGRADED (7 days)
ABUSE_DETECTED           # ANY → LOCKED
CREDIT_INTEGRITY_VIOLATION  # ANY → LOCKED
ADMIN_MANUAL_UNLOCK      # LOCKED → ACTIVE
USER_CANCELED            # ANY → CANCELED
MONTHLY_REFILL           # Credit refills
```

No silent mutations allowed.

---

## Background Jobs

### 1. Billing Cycle Jobs ([billing_cycle.py](../api/jobs/billing_cycle.py))

**Trigger**: Daily cron (00:00 UTC)

- **ExpireTrialsJob**: TRIAL → DOWNGRADED after 14 days
- **ExpireGraceJob**: GRACE → DOWNGRADED after 7 days
- **MonthlyRefillJob**: Refill credits monthly (FREE:0, STUDENT:1000, PROFESSIONAL:5000, POWER:20000)

### 2. Stripe Sync Jobs ([stripe_sync.py](../api/jobs/stripe_sync.py))

**Trigger**: Real-time webhooks

- **WebhookProcessorJob**: Process Stripe events → state transitions
- **PaymentReconciliationJob**: Reconcile local state with Stripe
- **PaymentRecoveryJob**: Retry failed payments on days 1, 3, 5 of grace

### 3. Credit Integrity Jobs ([credit_reconcile.py](../api/jobs/credit_reconcile.py))

**Trigger**: Nightly cron (02:00 UTC)

- **NegativeBalanceDetectionJob**: Detect negative balances → LOCKED
- **UsageReconciliationJob**: Reconcile usage events with credit deltas
- **CreditLeakDetectionJob**: Detect unauthorized credit changes → LOCKED

### 4. Abuse Detection Jobs ([abuse_scan.py](../api/jobs/abuse_scan.py))

**Trigger**: Hourly cron

- **GraceCyclingDetectionJob**: >3 grace cycles in 90 days → LOCKED
- **RetryAbuseDetectionJob**: >10 failed payment retries in 30 days → LOCKED
- **BotPatternDetectionJob**: ML confidence >0.85 → LOCKED

---

## Runtime Violation Guards ([guards.py](../api/jobs/guards.py))

Hard fails enforce frozen design at runtime:

1. **AuthorityGuard**: Only StateMutator can write protected fields
2. **IllegalTransitionGuard**: Block transitions not in legal matrix
3. **SilentMutationGuard**: All mutations must have reason codes
4. **StripeAuthorityGuard**: Stripe cannot lock/cancel accounts

All violations → `ValueError` with descriptive message.

---

## Invariants (FROZEN)

### 1. Single Authority
- ONLY `StateMutator` may write: `subscription_state`, `plan_id`, `grace_started_at`, `locked_at`, `downgraded_at`
- All other components request transitions via `orchestrator.request_transition()`

### 2. Legal Transitions Only
- Frozen matrix defines all legal transitions
- Illegal transitions rejected with clear error

### 3. Actor Authority
- Each actor has specific permissions
- Unauthorized transitions rejected

### 4. Every Mutation Has Reason
- All transitions require `ReasonCode`
- No silent mutations

### 5. Event Emission
- Append-only audit trail
- Every mutation emits events
- Immutable, replayable, correlated

### 6. Side Effects Isolated
- One failure ≠ all fail
- Max 3 retries per effect
- Non-blocking, async

### 7. Idempotent
- Same request twice → same result
- Dry-run support for all jobs

### 8. Deterministic
- Same input → same output
- Pure validation logic

### 9. No Rollback
- State is authoritative
- Side effect failures don't trigger state rollback

### 10. Stripe Boundary
- Stripe reports FACTS, doesn't command ACTIONS
- Orchestrator decides state transitions based on billing facts

---

## Test Coverage

**Location**: [tests/jobs/](../tests/jobs/)

### Core Infrastructure (test_step5.py) - 20 tests
- ✅ Legal/illegal transitions
- ✅ Actor authority enforcement
- ✅ Reason code validation
- ✅ No-op rejection
- ✅ Grace expiry preconditions
- ✅ Admin override
- ✅ Event emission
- ✅ Side effect isolation
- ✅ Idempotency
- ✅ No silent mutations
- ✅ End-to-end orchestrator flow

### Billing Cycle Jobs (test_billing_cycle.py) - 9 tests
- ✅ Trial expiry (14 days)
- ✅ Grace expiry (7 days)
- ✅ Monthly credit refills
- ✅ Dry-run support
- ✅ Error handling

**Total**: 29/29 tests passing in ~2s

---

## Production Deployment Notes

### V1 (In-Memory)
- StateMutator uses in-memory dictionary
- Event store uses in-memory list
- Side effects are mocked

### Production (Database)
- StateMutator queries `subscriptions` table with RLS
- Event store writes to `transition_events` table
- Side effects execute real operations (Redis, WebSockets, etc.)

### Migration Path
1. Implement database adapters for StateMutator, EventStore
2. Wire up real Stripe client
3. Implement real side effect executors
4. Deploy jobs with cron triggers
5. Monitor event stream for anomalies

---

## Freeze Checklist

- [x] Legal transition matrix defined and frozen
- [x] Actor permissions defined and frozen
- [x] Reason codes defined and frozen
- [x] Orchestrator implements single authority
- [x] Validator enforces legal transitions
- [x] Event emission for all mutations
- [x] Side effects isolated and retryable
- [x] Billing cycle jobs implemented
- [x] Stripe sync jobs implemented
- [x] Credit integrity jobs implemented
- [x] Abuse detection jobs implemented
- [x] Runtime guards implemented
- [x] Test coverage: 29/29 passing
- [x] Documentation complete

---

## Breaking Changes Policy

This specification is **FROZEN**. Any changes to:
- Legal transition matrix
- Actor permissions
- Reason codes
- Orchestrator authority
- Event schema

...require:
1. Written justification
2. Review by 2+ engineers
3. Migration plan for existing data
4. Updated tests
5. Version bump

---

## Contact

**Owner**: Backend Team  
**Reviewers**: Product, Security, Finance  
**Last Updated**: 2026-01-16  
**Next Review**: 2026-04-16 (Quarterly)

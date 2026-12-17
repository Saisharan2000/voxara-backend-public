# Slice 12 — Stripe Billing Boundary

**🔒 FROZEN CONTRACT**

Slice 12 is the **ONLY** entry point for Stripe events into the system.

---

## What Slice 12 IS

✅ **Stripe boundary layer**  
✅ **Webhook ingestion**  
✅ **Signature verification**  
✅ **Event deduplication**  
✅ **Normalization to canonical facts**  
✅ **Append-only fact emission**  

---

## What Slice 12 IS NOT

❌ Billing logic  
❌ Entitlement resolution  
❌ Credit system  
❌ Abuse handling  
❌ Domain logic  
❌ Feature gating  
❌ Plan enforcement  
❌ State mutation  

---

## Authority Boundary

```
┌─────────────────────────────────────────────────────────────┐
│                        Authority Chain                       │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  Stripe → Slice 12 → Slice 11 → Slice 10 → Slices 7/8      │
│           (normalize) (interpret) (resolve)  (enforce)       │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

| Layer | Allowed To |
|-------|------------|
| **Stripe** | Emit events only |
| **Slice 12** | Normalize facts only |
| **Slice 11** | Interpret & mutate state |
| **Slice 10** | Resolve entitlements |
| **Slice 7/8** | Enforce access |
| **Slices 1–6** | Untouched |

---

## Core Principle

> **Stripe reports what happened.**  
> **Slice 11 decides what it means.**

Slice 12 emits **facts**, not **commands**.

### Example

**Fact** (Slice 12):
```json
{
  "type": "PAYMENT_FAILED",
  "user_id": "abc-123",
  "occurred_at": "2026-01-14T10:00:00Z"
}
```

**Decision** (Slice 11):
- Enter GRACE state
- Schedule downgrade
- Lock account
- Refund credits

---

## Responsibilities

### ✅ Slice 12 Handles

1. **Webhook Ingestion**
   - Receive POST from Stripe
   - Validate headers
   - Parse raw payload

2. **Signature Verification**
   - Verify Stripe signature
   - Enforce timestamp window
   - Reject replays

3. **Deduplication**
   - Track event IDs
   - Prevent double-processing
   - Handle Stripe retries

4. **Normalization**
   - Map Stripe events → `BillingFactType`
   - Extract user_id
   - Preserve metadata
   - Handle unknown events

5. **Fact Emission**
   - Output `BillingFact` objects
   - Append-only semantics
   - Auditable trail

### ❌ Slice 12 Does NOT Handle

- Plan changes
- Credit refills
- Account locks
- Grace periods
- Downgrades
- Feature enforcement
- State transitions
- Entitlement updates

---

## Data Models

### 1. `StripeEvent` (Raw Input)

Raw webhook envelope from Stripe.

```python
StripeEvent(
    event_id="evt_1234567890",
    event_type="invoice.payment_succeeded",
    stripe_object_id="in_1234567890",
    payload={...},  # Full Stripe JSON
    received_at=datetime.utcnow(),
    livemode=True
)
```

**Rules:**
- Immutable
- Stored for audit
- Never interpreted by Slice 12

---

### 2. `BillingFactType` (Taxonomy)

🔒 **FROZEN ENUM**

Canonical set of billing events:

```python
PAYMENT_SUCCEEDED
PAYMENT_FAILED
SUBSCRIPTION_CREATED
SUBSCRIPTION_RENEWED
SUBSCRIPTION_CANCELED
SUBSCRIPTION_PAUSED
SUBSCRIPTION_RESUMED
SUBSCRIPTION_PAST_DUE
SUBSCRIPTION_REACTIVATED
DISPUTE_OPENED
DISPUTE_WON
DISPUTE_LOST
CHARGEBACK
REFUND_ISSUED
PAYMENT_METHOD_UPDATED
INVOICE_UPCOMING
INVOICE_FINALIZED
UNCLASSIFIED_EVENT
```

No logic. Just classification.

---

### 3. `BillingFact` (Normalized Output)

**THIS IS THE ONLY THING SLICE 12 EMITS.**

```python
BillingFact(
    fact_id=UUID("..."),
    user_id=UUID("..."),
    fact_type=BillingFactType.PAYMENT_SUCCEEDED,
    source="STRIPE",
    external_event_id="evt_1234567890",
    external_object_id="in_1234567890",
    occurred_at=datetime(...),
    metadata={
        "amount": 2000,
        "currency": "usd",
        "plan": "premium"
    }
)
```

**Rules:**
- Immutable
- Append-only
- Auditable
- Deterministic

---

### 4. `StripeEventProcessingResult`

Outcome of webhook processing.

```python
StripeEventProcessingResult(
    accepted=True,
    deduplicated=False,
    facts_emitted=[BillingFact(...)],
    error=None,
    event_id="evt_1234567890",
    processing_time_ms=45.2
)
```

---

## Protocol Interfaces

### 1. `StripeWebhookVerifier`

```python
def verify_signature(headers: dict, payload: bytes) -> bool
```

**Must:**
- Verify Stripe signature
- Enforce timestamp window
- Reject replays

**Must NOT:**
- Parse payload
- Store events
- Mutate state

---

### 2. `StripeEventDeduplicator`

```python
def is_duplicate(event_id: str) -> bool
def mark_processed(event_id: str) -> None
```

**Guarantees:**
- Each `event_id` processed exactly once
- Atomic check-and-set
- Race-condition safe

---

### 3. `StripeEventNormalizer`

```python
def normalize(event: StripeEvent) -> list[BillingFact]
```

**Rules:**
- Deterministic (same input → same output)
- Stateless
- No side effects
- No DB writes
- No business logic

**Examples:**

| Stripe Event | BillingFact |
|--------------|-------------|
| `invoice.payment_succeeded` | `PAYMENT_SUCCEEDED` |
| `invoice.payment_failed` | `PAYMENT_FAILED` |
| `customer.subscription.deleted` | `SUBSCRIPTION_CANCELED` |
| `charge.dispute.created` | `DISPUTE_OPENED` |
| Unknown event | `UNCLASSIFIED_EVENT` |

---

### 4. `StripeWebhookHandler`

```python
def handle_webhook(headers: dict, payload: bytes) -> StripeEventProcessingResult
```

**Pipeline:**
1. Verify signature → reject if invalid
2. Parse JSON → reject if malformed
3. Check deduplication → noop if duplicate
4. Normalize → BillingFacts
5. Return result

**HTTP Semantics:**

| Scenario | Result |
|----------|--------|
| Invalid signature | `401` |
| Malformed payload | `400` |
| Duplicate event | `200` (noop) |
| Success | `200` (processed) |
| Internal error | `500` |

---

## Webhook Flow

```
┌─────────────────────────────────────────────────────────────┐
│                    Stripe Webhook Pipeline                   │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  1. Stripe POST                                             │
│      ↓                                                       │
│  2. Verify Signature ────────────→ [REJECT if invalid]      │
│      ↓                                                       │
│  3. Check Deduplication ──────────→ [NOOP if duplicate]     │
│      ↓                                                       │
│  4. Parse StripeEvent                                       │
│      ↓                                                       │
│  5. Normalize → BillingFacts                                │
│      ↓                                                       │
│  6. Return Result                                           │
│      ↓                                                       │
│  7. Hand off to Slice 11 (NOT part of Slice 12)            │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

---

## Safety Guarantees

Slice 12 **MUST** be:

| Property | Meaning |
|----------|---------|
| **Idempotent** | Same event twice → no change |
| **Replay-safe** | Historical events can be reprocessed |
| **Ordering-agnostic** | Can handle out-of-order events |
| **Side-effect free** | Never mutates state |
| **Deterministic** | Same input → same output |
| **Stateless** | No session memory |
| **Isolated** | No core slice imports |

---

## Error Handling

| Failure | Slice 12 Response |
|---------|-------------------|
| Signature fails | `401 Unauthorized` |
| Payload invalid | `400 Bad Request` |
| Normalization fails | Emit `UNCLASSIFIED_EVENT` |
| Internal failure | `500 Internal Server Error` (Stripe retries) |
| Duplicate event | `200 OK` (noop) |

**Never retry unsafe operations.**

---

## Hybrid Billing Support

Slice 12 supports:
- ✅ Subscription billing
- ✅ Credit systems
- ✅ Add-ons
- ✅ Seat-based pricing
- ✅ Metered usage

But **implements none of them**.

Slice 12 just reports:
- "Payment succeeded for $20"
- "Subscription canceled"
- "Dispute opened"

Slice 11 decides:
- "Refill 200 credits"
- "Enter grace period"
- "Lock account"

---

## Integration Boundary

### ✅ Slice 12 Emits To:
- **Slice 11** (Background Enforcement) — interpret facts

### ❌ Slice 12 Does NOT Call:
- Slice 10 (Entitlements)
- Slice 7/8 (Transport)
- Core slices (1–6)

---

## Observability

Every Stripe event **MUST** be:
- ✅ Logged
- ✅ Deduplicated
- ✅ Stored
- ✅ Auditable
- ✅ Timestamped

Metrics to track:
- Events received
- Events deduplicated
- Events normalized
- Signature failures
- Processing time

---

## Stripe Failure Scenarios

| Scenario | Slice 12 Behavior |
|----------|-------------------|
| Stripe downtime | Nothing (wait) |
| Webhook delayed | Accept late event |
| Duplicate events | Deduplicate silently |
| Out-of-order events | Normalize + emit |
| Malformed event | Reject with `400` |
| Schema change | Emit `UNCLASSIFIED_EVENT` |

---

## Abuse Resistance

Slice 12 **MUST**:
- ✅ Deduplicate events
- ✅ Verify signatures
- ✅ Reject forged payloads
- ✅ Never trust client inputs
- ✅ Never mutate state
- ✅ Never skip idempotency

---

## Required Stripe Webhooks

Configure these in Stripe Dashboard:

```
checkout.session.completed
invoice.payment_succeeded
invoice.payment_failed
customer.subscription.updated
customer.subscription.deleted
charge.dispute.created
charge.dispute.closed
payment_method.attached
```

---

## Files

```
backend_v2/api/billing_boundary/
├── __init__.py          # Public exports
├── models.py            # Data contracts (frozen)
├── interface.py         # Protocols (frozen)
└── README.md            # This file
```

---

## Freeze Status

🔒 **FROZEN**

| Component | Status |
|-----------|--------|
| Authority boundaries | 🔒 Frozen |
| Data models | 🔒 Frozen |
| Event taxonomy | 🔒 Frozen |
| Protocols | 🔒 Frozen |
| Safety rules | 🔒 Frozen |
| Responsibility split | 🔒 Frozen |

---

## Next Steps

1. ✅ Contracts frozen (this document)
2. ⏳ Implement webhook handler (future slice)
3. ⏳ Integrate with Slice 11 (future slice)
4. ⏳ Deploy webhook endpoint (future slice)
5. ⏳ Configure Stripe webhooks (future slice)

---

## Questions?

**Q: Can Slice 12 update entitlements?**  
❌ No. Only Slice 11.

**Q: Can Slice 12 lock users?**  
❌ No. Only Slice 11.

**Q: Can Slice 12 refill credits?**  
❌ No. Only Slice 11.

**Q: What if Stripe sends a duplicate event?**  
✅ Deduplicated. No action taken.

**Q: What if we don't recognize the event type?**  
✅ Emit `UNCLASSIFIED_EVENT` fact.

**Q: Can Slice 12 call Slice 10?**  
❌ No. Only Slice 11 can.

---

**End of Slice 12 Boundary Contract**

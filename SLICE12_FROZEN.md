# 🔒 SLICE 12 — STRIPE BILLING BOUNDARY (FROZEN)

**Status:** FROZEN  
**Date:** January 14, 2026  
**Authority:** Contract Design Only  

---

## Executive Summary

Slice 12 is the **exclusive boundary** between Stripe and our internal billing system.

**Core Principle:**
> Stripe reports what happened. Slice 11 decides what it means.

**Scope:**
- Webhook ingestion
- Signature verification
- Event deduplication
- Fact normalization
- Append-only emission

**Out of Scope:**
- Billing logic
- Entitlement mutations
- Credit deductions
- Plan changes
- State transitions
- Feature enforcement

---

## 1. Purpose

Slice 12 converts:
```
External billing chaos → Deterministic internal events
```

### What Slice 12 Does
✅ Ingests Stripe webhooks  
✅ Verifies authenticity  
✅ Prevents duplicates  
✅ Normalizes to canonical facts  
✅ Emits immutable records  

### What Slice 12 Does NOT Do
❌ Enforce entitlements  
❌ Deduct credits  
❌ Touch domain logic  
❌ Touch transcripts  
❌ Touch sessions  
❌ Mutate plans directly  

---

## 2. Architecture Position

```
┌────────────────────────────────────────────────────────────┐
│                     Authority Chain                         │
├────────────────────────────────────────────────────────────┤
│                                                             │
│  Stripe Webhooks                                           │
│       ↓                                                     │
│  Slice 12 (Normalization)                                  │
│       ↓                                                     │
│  Slice 11 (Governance & Interpretation)                    │
│       ↓                                                     │
│  Slice 10 (Entitlement Resolution)                         │
│       ↓                                                     │
│  Slices 7/8 (Enforcement)                                  │
│                                                             │
└────────────────────────────────────────────────────────────┘
```

**Stripe does NOT get to decide anything.**  
**Stripe only reports facts.**

---

## 3. Responsibilities Matrix

| Layer | Allowed Actions |
|-------|----------------|
| **Stripe** | Emit events only |
| **Slice 12** | Normalize facts only |
| **Slice 11** | Interpret & mutate state |
| **Slice 10** | Resolve entitlements |
| **Slice 7/8** | Enforce access |
| **Slices 1–6** | Untouched |

---

## 4. Contract Objects (FROZEN)

### 4.1 `StripeEvent` (Raw Boundary)

Represents raw webhook payload.

```python
StripeEvent(
    event_id: str              # evt_1234567890
    event_type: str            # invoice.payment_succeeded
    stripe_object_id: str      # in_1234567890
    payload: dict              # Full Stripe JSON
    received_at: datetime      # UTC timestamp
    livemode: bool             # Production vs test
)
```

**Rules:**
- Immutable
- Stored for audit
- Never interpreted by Slice 12

---

### 4.2 `BillingFact` (Normalized Output)

**THIS IS THE ONLY THING SLICE 12 EMITS.**

```python
BillingFact(
    fact_id: UUID              # Internal unique ID
    user_id: UUID              # User this applies to
    fact_type: BillingFactType # Canonical event type
    source: str                # Always "STRIPE"
    external_event_id: str     # Stripe event_id
    external_object_id: str    # Stripe object ID
    occurred_at: datetime      # When it happened
    metadata: dict             # Additional context
)
```

**Rules:**
- Immutable
- Append-only
- Auditable
- Deterministic

---

### 4.3 `BillingFactType` (Frozen Taxonomy)

🔒 **CANONICAL EVENT SET**

```python
# Payment Events
PAYMENT_SUCCEEDED
PAYMENT_FAILED

# Subscription Lifecycle
SUBSCRIPTION_CREATED
SUBSCRIPTION_RENEWED
SUBSCRIPTION_CANCELED
SUBSCRIPTION_PAUSED
SUBSCRIPTION_RESUMED
SUBSCRIPTION_PAST_DUE
SUBSCRIPTION_REACTIVATED

# Disputes & Chargebacks
DISPUTE_OPENED
DISPUTE_WON
DISPUTE_LOST
CHARGEBACK

# Refunds
REFUND_ISSUED

# Payment Methods
PAYMENT_METHOD_UPDATED

# Invoices
INVOICE_UPCOMING
INVOICE_FINALIZED

# Fallback
UNCLASSIFIED_EVENT
```

**No interpretation. Just facts.**

---

### 4.4 `StripeEventProcessingResult`

```python
StripeEventProcessingResult(
    accepted: bool                    # Successfully processed?
    deduplicated: bool                # Was it a duplicate?
    facts_emitted: list[BillingFact]  # Normalized output
    error: Optional[str]              # Error message
    event_id: Optional[str]           # Stripe event ID
    processing_time_ms: Optional[float]  # Performance metric
)
```

---

## 5. Protocol Interfaces (FROZEN)

### 5.1 `StripeWebhookVerifier`

```python
def verify_signature(headers: dict, payload: bytes) -> bool
```

**Responsibilities:**
- Signature verification
- Replay protection
- Timestamp window enforcement

**Must NOT:**
- Parse payload
- Store events
- Mutate state

---

### 5.2 `StripeEventDeduplicator`

```python
def is_duplicate(event_id: str) -> bool
def mark_processed(event_id: str) -> None
```

**Guarantees:**
- Same Stripe event never processed twice
- Atomic check-and-set
- Race-condition safe

---

### 5.3 `StripeEventNormalizer`

```python
def normalize(event: StripeEvent) -> list[BillingFact]
```

**Rules:**
- Deterministic
- Stateless
- Idempotent
- No DB writes
- No entitlement logic

**Example Mappings:**

| Stripe Event | BillingFact |
|--------------|-------------|
| `invoice.payment_succeeded` | `PAYMENT_SUCCEEDED` |
| `invoice.payment_failed` | `PAYMENT_FAILED` |
| `customer.subscription.deleted` | `SUBSCRIPTION_CANCELED` |
| `charge.dispute.created` | `DISPUTE_OPENED` |
| Unknown | `UNCLASSIFIED_EVENT` |

---

### 5.4 `StripeWebhookHandler`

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
- Invalid signature → `401`
- Malformed payload → `400`
- Duplicate event → `200` (noop)
- Success → `200` (processed)
- Internal error → `500`

---

## 6. Webhook Flow (Canonical)

```
┌─────────────────────────────────────────────────────────────┐
│                  Stripe Webhook Pipeline                     │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  Phase 1: Transport Verification                            │
│    • Receive HTTP POST from Stripe                          │
│    • Verify signature using Stripe signing secret           │
│    • Reject if invalid                                      │
│    • Extract raw event payload                              │
│    → Output: VerifiedStripeEvent                            │
│                                                              │
│  Phase 2: Deduplication                                     │
│    • Check if event_id already seen                         │
│    • If yes → drop                                          │
│    • If no → persist                                        │
│    → Output: NewStripeEvent or DuplicateStripeEvent         │
│                                                              │
│  Phase 3: Normalization                                     │
│    • Map Stripe event type → BillingFactType                │
│    • Extract user_id from metadata                          │
│    • Preserve occurred_at timestamp                         │
│    • Include relevant metadata                              │
│    → Output: BillingFact                                    │
│                                                              │
│  Phase 4: Fact Emission                                     │
│    • Emit immutable fact                                    │
│    • Append-only semantics                                  │
│    • No state mutation                                      │
│    → Output: List[BillingFact]                              │
│                                                              │
│  Phase 5: Handoff to Slice 11                               │
│    • Slice 12 does NOT interpret facts                      │
│    • Slice 11 decides state transitions                     │
│    • Slice 11 decides grace/locks/downgrades                │
│    → Authority transfer complete                            │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

---

## 7. Idempotency Model

Slice 12 **MUST** guarantee:

| Property | Meaning |
|----------|---------|
| **Idempotent** | Same event twice → no change |
| **Replay-safe** | Historical events can be reprocessed |
| **Ordering-agnostic** | Can handle out-of-order events |
| **Side-effect free** | Never mutates state |
| **Deterministic** | Same input → same output |
| **Stateless** | No session memory |

---

## 8. Error Handling

| Scenario | Slice 12 Response |
|----------|-------------------|
| Signature fails | `401 Unauthorized` |
| Payload invalid | `400 Bad Request` |
| Normalization fails | Emit `UNCLASSIFIED_EVENT` fact |
| Internal failure | `500 Internal Server Error` (Stripe retries) |
| Duplicate event | `200 OK` (noop) |

**Never retry unsafe operations.**

---

## 9. Hybrid Billing Support

We are using: **Subscription + Credits**

**Stripe tracks:**
- Subscription status
- Payment success/failure
- Invoices
- Disputes

**Slice 12 converts that into:**
- `PAYMENT_FAILED`
- `SUBSCRIPTION_RENEWED`
- `DISPUTE_OPENED`

**Slice 11 then decides:**
- `GRACE`
- `LOCKED`
- `DOWNGRADED`
- `REFILL`
- `FREEZE`

---

## 10. Abuse Resistance

Slice 12 **MUST**:
- ✅ Deduplicate events
- ✅ Verify signatures
- ✅ Reject forged payloads
- ✅ Never trust client inputs
- ✅ Never mutate state
- ✅ Never skip idempotency

---

## 11. Required Stripe Webhooks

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

## 12. Observability

Every Stripe event **MUST** be:
- ✅ Logged
- ✅ Deduplicated
- ✅ Stored
- ✅ Auditable
- ✅ Timestamped

**Metrics:**
- Events received
- Events deduplicated
- Events normalized
- Signature failures
- Processing time
- Unknown event types

---

## 13. Safety Rules (LOCKED)

Slice 12 must always be:

1. **Deterministic**
   - Same input → same output

2. **Idempotent**
   - Safe to replay

3. **Replay-safe**
   - Historical events can be reprocessed

4. **Stateless**
   - No session memory

5. **Append-only**
   - Facts never change

6. **Non-mutating**
   - Never changes state

---

## 14. Authority Boundaries (LOCKED)

### Slice 12 CAN:
✅ Receive webhooks  
✅ Verify signatures  
✅ Deduplicate events  
✅ Normalize to facts  
✅ Emit BillingFacts  

### Slice 12 CANNOT:
❌ Modify entitlements  
❌ Deduct credits  
❌ Lock accounts  
❌ Change plan  
❌ Handle abuse  
❌ Gate features  
❌ Call core slices  
❌ Update user state  

---

## 15. Freeze Scope

🔒 **FROZEN COMPONENTS**

| Component | Status |
|-----------|--------|
| Event taxonomy | 🔒 Frozen |
| BillingFact schema | 🔒 Frozen |
| Boundary rules | 🔒 Frozen |
| Responsibility split | 🔒 Frozen |
| Authority separation | 🔒 Frozen |
| Protocol interfaces | 🔒 Frozen |
| Safety rules | 🔒 Frozen |
| Idempotency semantics | 🔒 Frozen |
| Hybrid billing compatibility | 🔒 Frozen |

---

## 16. File Structure

```
backend_v2/api/billing_boundary/
├── __init__.py          # Public exports
├── models.py            # Data contracts (frozen)
├── interface.py         # Protocols (frozen)
└── README.md            # Documentation
```

---

## 17. Integration Points

### Inbound (from Stripe):
- HTTP POST webhook endpoint
- Stripe signature header
- Raw JSON payload

### Outbound (to Slice 11):
- `List[BillingFact]`
- Append-only event stream
- No RPC calls

### NOT Connected To:
❌ Slice 10 (Entitlements)  
❌ Slice 7/8 (Transport)  
❌ Core slices (1–6)  

---

## 18. Why This Matters

This design prevents:

❌ Stripe bypassing your business logic  
❌ Double charging  
❌ Free plan escalation  
❌ Silent billing errors  
❌ Inconsistent entitlements  
❌ Replay bugs  
❌ Manual corruption  

---

## 19. Current System State

At this point you now have:

| Slice | Status |
|-------|--------|
| Slice 1–6 | 🔒 Frozen (Core) |
| Slice 7 | 🔒 Frozen (REST) |
| Slice 8 | 🔒 Frozen (Streaming) |
| Slice 9 | 🔒 Frozen (Q&A Core) |
| Slice 10 | 🔒 Frozen (Entitlements) |
| Slice 11 (Steps 1–4) | 🔒 Frozen (Enforcement) |
| Slice 11 Step 5 | 🔒 Frozen (Job Contracts) |
| **Slice 12** | **🔒 Frozen (Stripe Ingress)** |

---

## 20. Next Steps

### Immediate (Contract Phase - COMPLETE):
✅ Define Slice 12 Contracts  
✅ Freeze data models  
✅ Freeze protocols  
✅ Document boundaries  

### Future (Implementation Phase):
⏳ Implement webhook handler  
⏳ Implement signature verifier  
⏳ Implement deduplicator  
⏳ Implement normalizer  
⏳ Deploy webhook endpoint  
⏳ Configure Stripe webhooks  
⏳ Integrate with Slice 11  

---

## 21. Approval & Lock

**Status:** 🔒 **FROZEN**

**Date:** January 14, 2026

**Authority:** Contract Design Complete

**No structural or semantic changes allowed beyond this point without a formal unfreeze.**

---

## 22. FAQ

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

**Q: What if signature verification fails?**  
✅ Reject with `401 Unauthorized`.

**Q: How do we handle out-of-order events?**  
✅ Slice 12 normalizes all events independently. Slice 11 resolves ordering.

**Q: What if Stripe changes their schema?**  
✅ Emit `UNCLASSIFIED_EVENT`. Monitor and update normalizer.

---

**End of Slice 12 Frozen Design**

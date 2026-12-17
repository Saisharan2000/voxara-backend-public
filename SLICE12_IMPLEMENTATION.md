# Slice 12 — Implementation Guide

**Status:** ✅ IMPLEMENTED  
**Date:** January 14, 2026  

---

## Overview

Slice 12 (Stripe Billing Boundary) has been fully implemented following the frozen design specifications.

**What Was Built:**
- Signature verification with HMAC-SHA256
- Event deduplication (in-memory + Redis)
- Event normalization (Stripe → BillingFacts)
- Webhook handler orchestration
- FastAPI endpoint integration
- Configuration management

---

## File Structure

```
backend_v2/api/billing_boundary/
├── __init__.py                 # Public exports
├── models.py                   # Frozen data contracts
├── interface.py                # Frozen protocols
├── verifier.py                 # Signature verification
├── deduplicator.py             # Event deduplication
├── normalizer.py               # Event normalization
├── handler.py                  # Webhook orchestration
├── routes.py                   # FastAPI endpoints
├── config.py                   # Configuration
└── README.md                   # Documentation
```

---

## Implementation Details

### 1. Signature Verifier (`verifier.py`)

**Class:** `StripeSignatureVerifier`

**Features:**
- HMAC-SHA256 signature validation
- Constant-time comparison (timing-attack resistant)
- Timestamp window enforcement (prevents replay attacks)
- Graceful error handling (never raises)

**Usage:**
```python
verifier = StripeSignatureVerifier(
    webhook_secret="whsec_...",
    timestamp_tolerance_seconds=300,
)

is_valid = verifier.verify_signature(headers, payload)
```

**Security:**
- Uses `hmac.compare_digest` for constant-time comparison
- Validates timestamp within 5-minute window (configurable)
- Supports multiple v1 signatures (Stripe retry mechanism)

---

### 2. Event Deduplicator (`deduplicator.py`)

**Classes:**
- `InMemoryEventDeduplicator` — Development/testing (thread-safe)
- `RedisEventDeduplicator` — Production (distributed-safe)

**Features:**
- Atomic check-and-set operations
- TTL-based expiry (prevents memory leaks)
- Race-condition safe
- Periodic cleanup (in-memory only)

**Usage:**
```python
# Development
deduplicator = InMemoryEventDeduplicator(ttl_hours=72)

# Production
deduplicator = RedisEventDeduplicator(
    redis_client=redis.Redis(...),
    ttl_seconds=259200,  # 72 hours
)

if not deduplicator.is_duplicate(event_id):
    # Process event
    deduplicator.mark_processed(event_id)
```

**Production Notes:**
- **Must** use Redis in production (not in-memory)
- Redis uses SETEX for atomic set-with-TTL
- Keys: `stripe:event:{event_id}`

---

### 3. Event Normalizer (`normalizer.py`)

**Class:** `StripeEventNormalizerImpl`

**Features:**
- Maps 20+ Stripe event types → BillingFactType
- Extracts user_id from metadata
- Preserves Stripe timestamps
- Handles unknown events gracefully (UNCLASSIFIED_EVENT)

**Supported Event Mappings:**

| Stripe Event | BillingFactType |
|--------------|----------------|
| `invoice.payment_succeeded` | `PAYMENT_SUCCEEDED` |
| `invoice.payment_failed` | `PAYMENT_FAILED` |
| `customer.subscription.created` | `SUBSCRIPTION_CREATED` |
| `customer.subscription.deleted` | `SUBSCRIPTION_CANCELED` |
| `charge.dispute.created` | `DISPUTE_OPENED` |
| `charge.refunded` | `REFUND_ISSUED` |
| Unknown | `UNCLASSIFIED_EVENT` |

**Metadata Extraction:**
- Amount & currency
- Plan details
- Subscription items
- Status changes
- Dispute reasons
- Previous attributes (for updates)

**Usage:**
```python
normalizer = StripeEventNormalizerImpl()
facts = normalizer.normalize(stripe_event)
```

**Safety:**
- Never raises exceptions
- Deterministic (same input → same output)
- Stateless (no instance variables)
- No DB calls
- No business logic

---

### 4. Webhook Handler (`handler.py`)

**Class:** `StripeWebhookHandlerImpl`

**Pipeline:**
1. Verify signature → Reject if invalid (401)
2. Parse JSON → Reject if malformed (400)
3. Check deduplication → Noop if duplicate (200)
4. Normalize → BillingFacts
5. Mark processed
6. Return result

**Usage:**
```python
handler = StripeWebhookHandlerImpl(
    verifier=verifier,
    deduplicator=deduplicator,
    normalizer=normalizer,
)

result = handler.handle_webhook(headers, payload)
```

**Result Structure:**
```python
StripeEventProcessingResult(
    accepted=True,
    deduplicated=False,
    facts_emitted=[BillingFact(...)],
    error=None,
    event_id="evt_123",
    processing_time_ms=45.2,
)
```

**Error Handling:**
- Invalid signature → `accepted=False, error="Invalid signature"`
- Malformed payload → `accepted=False, error="Malformed payload"`
- Duplicate event → `accepted=True, deduplicated=True`
- Internal error → `accepted=False, error="Internal error: ..."`

**Observability:**
- Logs all events (INFO level)
- Measures processing time
- Includes structured logging fields
- Never raises to caller

---

### 5. FastAPI Endpoint (`routes.py`)

**Routes:**
- `POST /webhooks/stripe` — Webhook receiver
- `GET /webhooks/stripe/health` — Health check

**Endpoint Behavior:**

```
POST /webhooks/stripe
Headers:
  Stripe-Signature: t=...,v1=...
Body: Raw JSON (bytes)

Response Codes:
  200 OK       — Success (processed or deduplicated)
  401 Unauthorized — Invalid signature
  400 Bad Request  — Malformed payload
  500 Internal Server Error — Processing error
```

**Response Body:**
```json
{
  "accepted": true,
  "deduplicated": false,
  "facts_emitted": 1,
  "event_id": "evt_123",
  "processing_time_ms": 45.2,
  "error": null
}
```

**Health Check:**
```
GET /webhooks/stripe/health

Response:
{
  "status": "operational",
  "service": "stripe_webhooks",
  "deduplication": {
    "total_events_tracked": 42
  }
}
```

---

### 6. Configuration (`config.py`)

**Class:** `StripeConfig`

**Environment Variables:**

```bash
STRIPE_WEBHOOK_SECRET=whsec_...
STRIPE_WEBHOOK_TOLERANCE_SECONDS=300
STRIPE_DEDUP_TTL_HOURS=72
STRIPE_DEDUP_BACKEND=redis
STRIPE_REDIS_URL=redis://localhost:6379
STRIPE_ENABLE_WEBHOOK_LOGGING=true
STRIPE_LOG_RAW_PAYLOADS=false  # ⚠️ Contains PII
```

**Usage:**
```python
from backend_v2.api.billing_boundary.config import get_stripe_config

config = get_stripe_config()
print(config.webhook_secret)
```

**Validation:**
```python
from backend_v2.api.billing_boundary.config import validate_stripe_config

errors = validate_stripe_config(config)
if errors:
    raise ValueError(f"Invalid config: {errors}")
```

---

## Integration with FastAPI App

**Step 1: Import Router**

```python
# backend_v2/api/__init__.py or main.py
from backend_v2.api.billing_boundary import webhook_router

app = FastAPI()
app.include_router(webhook_router)
```

**Step 2: Configure Environment**

```bash
# .env
STRIPE_WEBHOOK_SECRET=whsec_your_actual_secret_here
STRIPE_DEDUP_BACKEND=redis
STRIPE_REDIS_URL=redis://localhost:6379
```

**Step 3: Start Server**

```bash
uvicorn backend_v2.api.main:app --reload --port 8000
```

**Step 4: Test Endpoint**

```bash
curl http://localhost:8000/webhooks/stripe/health
```

---

## Stripe Dashboard Configuration

**Step 1: Get Webhook Endpoint URL**

Production:
```
https://yourdomain.com/webhooks/stripe
```

Development (using ngrok):
```bash
ngrok http 8000
# Use: https://abc123.ngrok.io/webhooks/stripe
```

**Step 2: Configure Webhooks in Stripe**

1. Go to: https://dashboard.stripe.com/webhooks
2. Click "Add endpoint"
3. Enter URL: `https://yourdomain.com/webhooks/stripe`
4. Select events to listen for:
   - `checkout.session.completed`
   - `invoice.payment_succeeded`
   - `invoice.payment_failed`
   - `customer.subscription.updated`
   - `customer.subscription.deleted`
   - `charge.dispute.created`
   - `charge.dispute.closed`
   - `payment_method.attached`

**Step 3: Copy Webhook Secret**

Stripe will show: `whsec_...`

Add to environment:
```bash
STRIPE_WEBHOOK_SECRET=whsec_actual_secret_from_stripe
```

---

## Testing

### Unit Tests

```python
# Test signature verification
def test_signature_verification():
    verifier = StripeSignatureVerifier(webhook_secret="whsec_test")
    # Test with valid signature
    # Test with invalid signature
    # Test with expired timestamp

# Test deduplication
def test_deduplication():
    dedup = InMemoryEventDeduplicator()
    assert not dedup.is_duplicate("evt_123")
    dedup.mark_processed("evt_123")
    assert dedup.is_duplicate("evt_123")

# Test normalization
def test_normalization():
    normalizer = StripeEventNormalizerImpl()
    event = StripeEvent(...)
    facts = normalizer.normalize(event)
    assert len(facts) == 1
    assert facts[0].fact_type == BillingFactType.PAYMENT_SUCCEEDED
```

### Integration Tests

**Test with Stripe CLI:**

```bash
# Install Stripe CLI
brew install stripe/stripe-cli/stripe

# Login
stripe login

# Forward webhooks to local endpoint
stripe listen --forward-to localhost:8000/webhooks/stripe

# Trigger test events
stripe trigger invoice.payment_succeeded
stripe trigger customer.subscription.created
```

**Test with cURL:**

```bash
# Mock webhook (won't pass signature verification unless using MockVerifier)
curl -X POST http://localhost:8000/webhooks/stripe \
  -H "Content-Type: application/json" \
  -H "Stripe-Signature: t=123,v1=abc" \
  -d '{
    "id": "evt_test_123",
    "type": "invoice.payment_succeeded",
    "data": {
      "object": {
        "id": "in_123",
        "metadata": {"user_id": "550e8400-e29b-41d4-a716-446655440000"}
      }
    },
    "livemode": false,
    "created": 1234567890
  }'
```

---

## Monitoring & Observability

### Logs

All webhook events are logged with structured fields:

```python
logger.info(
    "Processed Stripe event: evt_123",
    extra={
        "event_id": "evt_123",
        "event_type": "invoice.payment_succeeded",
        "facts_emitted": 1,
        "accepted": True,
        "deduplicated": False,
        "processing_time_ms": 45.2,
    }
)
```

### Metrics to Track

- **Events received**: Count per event type
- **Events deduplicated**: Rate of duplicate events
- **Signature failures**: Authentication failures
- **Processing time**: P50, P95, P99 latencies
- **Facts emitted**: Count by BillingFactType
- **Errors**: Malformed payloads, internal errors

### Alerts

**Critical:**
- Signature verification failing consistently
- Processing time > 1 second
- Internal errors > 5%

**Warning:**
- Deduplication rate > 20%
- Unknown event types appearing

---

## Production Checklist

### Security

- [ ] Use real Stripe webhook secret (not test secret)
- [ ] Enable HTTPS only (no HTTP)
- [ ] Verify signature on all requests
- [ ] Never log raw payloads (contains PII)
- [ ] Use environment variables (never hardcode secrets)

### Reliability

- [ ] Use Redis for deduplication (not in-memory)
- [ ] Set reasonable TTL (72 hours recommended)
- [ ] Enable request timeout (< 30 seconds)
- [ ] Implement retry logic (Stripe handles this)
- [ ] Monitor deduplication stats

### Performance

- [ ] Optimize Redis connection pooling
- [ ] Cache normalizer mappings (already done)
- [ ] Use async/await for I/O operations
- [ ] Set max payload size (< 1MB)

### Observability

- [ ] Enable structured logging
- [ ] Track processing time metrics
- [ ] Monitor signature failure rate
- [ ] Alert on error spikes
- [ ] Audit all events to storage

---

## Next Steps

### Immediate (Complete):
✅ Signature verification implemented  
✅ Deduplication implemented  
✅ Normalization implemented  
✅ Webhook handler implemented  
✅ FastAPI endpoint created  
✅ Configuration added  

### Future (Slice 11 Integration):
⏳ Connect to Slice 11 (Background Enforcement)  
⏳ Emit BillingFacts to event bus  
⏳ Implement fact persistence  
⏳ Add dead-letter queue for failures  
⏳ Integrate with entitlement system  

### Production Deployment:
⏳ Deploy webhook endpoint  
⏳ Configure Stripe webhooks  
⏳ Set up Redis cluster  
⏳ Enable monitoring/alerting  
⏳ Document runbooks  

---

## Troubleshooting

### Signature Verification Fails

**Symptoms:**
- 401 Unauthorized responses
- "Invalid signature" errors

**Solutions:**
1. Check webhook secret is correct (`whsec_...`)
2. Verify secret matches Stripe dashboard
3. Ensure using raw body (not parsed JSON)
4. Check timestamp tolerance (default 5 min)
5. Test with Stripe CLI

### Events Not Deduplicating

**Symptoms:**
- Same event processed multiple times
- Duplicate facts emitted

**Solutions:**
1. Check deduplicator implementation (use Redis)
2. Verify TTL is set correctly
3. Check Redis connection
4. Ensure `mark_processed` is called after normalization

### Unknown Event Types

**Symptoms:**
- `UNCLASSIFIED_EVENT` facts emitted
- Warnings in logs

**Solutions:**
1. Check if new Stripe event type
2. Add mapping to normalizer
3. Deploy updated normalizer
4. Monitor for new event types

### No user_id in Events

**Symptoms:**
- Empty facts list
- "No user_id" warnings

**Solutions:**
1. Add `user_id` to Stripe customer metadata
2. Add `user_id` to subscription metadata
3. Update customer creation flow
4. Verify metadata extraction logic

---

## Architecture Compliance

✅ **Authority Boundaries:** Slice 12 only normalizes, never enforces  
✅ **Idempotency:** Replay-safe, deterministic  
✅ **Isolation:** No core slice imports  
✅ **Immutability:** BillingFacts are frozen  
✅ **Safety:** Never raises to caller  
✅ **Observability:** Full logging & metrics  

---

**End of Implementation Guide**

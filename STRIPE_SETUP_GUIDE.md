# Stripe Integration Setup Guide

## Track 6 Requirement
Track 6 requires functional Stripe integration to test billing API and webhook endpoints.

## Quick Setup (5 minutes)

### Step 1: Create Stripe Account
1. Go to https://stripe.com/
2. Sign up (free, no credit card required)
3. Stay in **Test Mode** (toggle in top-right)

### Step 2: Get API Keys
1. Navigate to: Developers → API Keys
2. Copy these keys:
   - **Secret key** (sk_test_xxxx) - Server-side only
   - **Publishable key** (pk_test_xxxx) - Client-side

### Step 3: Install Stripe CLI (for webhook testing)
```powershell
# Install with Scoop
scoop install stripe

# OR download from: https://github.com/stripe/stripe-cli/releases
```

### Step 4: Start Stripe CLI Webhook Forwarding
```powershell
cd C:\Users\<user>\Desktop\voice-notes-ai\backend_v2

# Login to Stripe
stripe login

# Forward webhooks to local server
stripe listen --forward-to localhost:8000/webhooks/stripe
```

This command will output a **Webhook Signing Secret** (whsec_xxxx) - copy this!

### Step 5: Update .env File
Edit `backend_v2/.env` and add:
```env
# Stripe Configuration (Test Mode)
STRIPE_SECRET_KEY=sk_test_YOUR_KEY_HERE
STRIPE_PUBLISHABLE_KEY=pk_test_YOUR_KEY_HERE
STRIPE_WEBHOOK_SECRET=whsec_YOUR_SECRET_HERE
```

### Step 6: Test Webhooks
```powershell
# In another terminal, trigger test events
stripe trigger payment_intent.succeeded
stripe trigger invoice.paid
stripe trigger invoice.payment_failed
```

---

## Track 6 Test Requirements

### Minimal Setup for Track 6
You only need:
- ✅ Test mode API keys (free)
- ✅ Stripe CLI for webhook forwarding
- ✅ No real payment methods
- ✅ No product/price setup needed (tests use mock data)

### What Track 6 Will Test
1. **Authentication Flow** - GET /billing/credits with JWT
2. **Checkout Session Creation** - POST /billing/checkout
3. **Webhook Processing** - POST /webhooks/stripe
   - invoice.paid event
   - invoice.payment_failed event
   - Duplicate event handling (idempotency)

---

## Alternative: Mock Stripe for Testing

If you want to proceed with Track 6 tests without real Stripe setup, you can:

### Option A: Use Mock Stripe Client
Modify `api/dependencies.py` to return a mock client:
```python
def get_stripe_client() -> StripeClient:
    """Get Stripe client (mocked for testing)."""
    api_key = os.getenv("STRIPE_SECRET_KEY", "sk_test_mock")
    # Return mock client that doesn't call real Stripe API
    return MockStripeClient(api_key=api_key)
```

### Option B: Skip Billing Tests
Run only non-billing tests:
- ✅ Authentication flow
- ✅ Session management
- ✅ Dictation endpoints
- ⏭️ Skip billing/webhook tests

---

## Production Setup (After Track 6)

For production deployment:
1. Create **Stripe Products** in Dashboard
2. Set up **Pricing Plans** (Free, Basic, Pro)
3. Configure **Production webhook endpoint**
4. Switch to **Live Mode**
5. Update .env with live keys (sk_live_xxx)

---

## Next Steps

**Choose one:**
1. **Quick Setup**: Install Stripe CLI + get test keys (5 min)
2. **Mock Testing**: Continue with mock Stripe (tests will be synthetic)
3. **Skip for Now**: Complete Track 6 DI setup, defer Stripe testing

Which approach would you like to take?

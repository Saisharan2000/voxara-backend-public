# Voice Notes AI - Official Pricing Model

> ⚠️ **PRICING SUPERSEDED by DECISION_LOG AD-013 (2026-06-04).** Current tier decision:
> **Free $0 · Starter $6.99 (coupon-driven free entry) · Pro ~$9–10 (main engine) · Power ~$14.99 (cost-verify pending)** — $49.99 dropped.
> Tier on cost-to-serve, never by withholding core value. Reprice on measured per-user cost after on-device STT (v1.2).
> The credit/economics analysis below remains useful reference, but the tier prices above are authoritative.

**Last Updated:** February 9, 2026  
**Status:** 🚨 REQUIRES IMMEDIATE ADJUSTMENT - Current model unprofitable  
**Revenue Model:** Mobile IAP Only (Google Play + Apple App Store)

---

## 🎯 Executive Summary

**CRITICAL FINDING:** Current credit allocations result in **30-400% losses per paying customer** due to:
1. Mobile platform fees (30%) reducing revenue by 1/3
2. Deepgram transcription costs ($0.0059/min) 
3. Backend credit allocations 10x higher than sustainable levels

**REQUIRED ACTION:** Reduce credits by 80-90% OR increase prices 3-4x OR implement strict usage monitoring.

---

## 📊 Current Pricing (Mobile IAP)

### Google Play / Apple App Store SKUs

| Product ID | Display Price | Platform Fee | Net Revenue | Status |
|------------|--------------|--------------|-------------|---------|
| FREE | $0.00 | $0.00 | $0.00 | ✅ Loss leader OK |
| STUDENT_MONTHLY | $6.99 | -$2.10 (30%) | $4.89 | ⚠️ Margin depends on usage |
| PRO_MONTHLY | **$9.99** | -$3.00 (30%) | **$6.99** | ❌ UNPROFITABLE |
| PRO_YEARLY | $99.99 | -$30.00 (30%) | $69.99 | ⚠️ Break-even possible |
| BUSINESS_MONTHLY | **$29.99** | -$9.00 (30%) | **$20.99** | ⚠️ 34% margin (below 50% target) |
| BUSINESS_YEARLY | $299.99 | -$90.00 (30%) | $209.99 | ✅ Profitable if monitored |

**Note:** After first year of subscription, platform fee drops to 15% (Google/Apple policy).

---

## 💰 Unit Economics Analysis (Worst-Case: User Maxes Out Credits)

### Cost Structure Per User
- **Deepgram Nova-3 STT:** $0.0059 per minute of audio transcribed
- **AWS/Supabase Infrastructure:** $1.50-3.50 per user/month (scales with usage)
- **Platform Fees:** 30% for first year, 15% for subsequent years

### FREE Tier (Customer Acquisition)
```
📊 ECONOMICS:
Revenue:           $0.00
Costs:
  - Deepgram (300 min):  $1.77
  - AWS/Supabase:        $0.50
  - Total Cost:          $2.27
Margin:            -$2.27 (100% loss)

✅ VERDICT: Acceptable loss leader
💡 STRATEGY: 80% of free users never convert → Limit features to encourage upgrades
```

---

### STUDENT Tier ($6.99/month)

**OPTION A: Current Backend Allocation (2,000 credits)**
```
📊 ECONOMICS:
Gross Revenue:     $6.99
Net Revenue:       $4.89 (after 30% platform fee)

Costs (if user consumes all 2,000 credits):
  - Deepgram (2,000 min):    $11.80
  - AWS/Supabase:             $2.00
  - Total Cost:              $13.80

Margin:            -$8.91 (182% LOSS!)

❌ VERDICT: CATASTROPHICALLY UNPROFITABLE
```

**OPTION B: Sustainable Allocation (500 credits)**
```
📊 ECONOMICS:
Net Revenue:       $4.89

Costs:
  - Deepgram (500 min):      $2.95
  - AWS/Supabase:            $1.50
  - Total Cost:              $4.45

Margin:            $0.44 (9% profit)
Target 50% Margin: -89% short

⚠️ VERDICT: Break-even only, not profitable enough
💡 RECOMMENDATION: Either remove tier OR increase to $9.99 to match PRO
```

---

### PROFESSIONAL Tier ($9.99/month) - PRIMARY TIER

**OPTION A: Current Backend Allocation (6,000 credits) ❌**
```
📊 ECONOMICS:
Gross Revenue:     $9.99  
Net Revenue:       $6.99 (after 30% platform fee)

Costs (if user consumes all 6,000 credits):
  - Deepgram (6,000 min):    $35.40  
  - AWS/Supabase:             $2.50
  - Total Cost:              $37.90

Margin:            -$30.91 (443% LOSS!)
ROI:               -442%

❌ VERDICT: EVERY PAYING CUSTOMER LOSES $31/MONTH
🚨 BLOCKER: Cannot launch with this allocation
```

**OPTION B: Test Products Allocation (600 credits) - FROM test_products.py**
```
📊 ECONOMICS:
Net Revenue:       $6.99

Costs (if user consumes 600 credits):
  - Deepgram (600 min):      $3.54
  - AWS/Supabase:            $1.50  
  - Total Cost:              $5.04

Margin:            $1.95 (28% profit)
Target 50% Margin: -44% short

⚠️ VERDICT: Profitable but below target
💡 ACCEPTABLE if typical usage is 60-70% (420 credits)
```

**OPTION C: 50% Margin Target (650 credits) ✅ RECOMMENDED**
```
📊 ECONOMICS:
Net Revenue:       $6.99

Costs:
  - Deepgram (650 min):      $3.84
  - AWS/Supabase:            $1.50
  - Total Cost:              $5.34

Margin:            $1.65 (24%)... wait, that's not 50%

Let me recalculate for TRUE 50% margin:
  - Target profit: $6.99 × 0.50 = $3.50
  - Available for costs: $6.99 - $3.50 = $3.49
  - Reserved for AWS: $1.50
  - Available for Deepgram: $3.49 - $1.50 = $1.99
  - Affordable credits: $1.99 / $0.0059 = 337 minutes

Margin:            $3.50 (50% profit)

✅ VERDICT: Mathematically correct for 50% target
⚠️ RISK: Only 337 minutes/month (11 min/day) may feel restrictive
💡 RECOMMENDATION: 400-500 minutes balances margin + UX
```

---

### BUSINESS Tier ($29.99/month)

**OPTION A: Current Backend Allocation (15,000 credits) ❌**
```
📊 ECONOMICS:
Gross Revenue:     $29.99
Net Revenue:       $20.99 (after 30% platform fee)

Costs (if user consumes all 15,000 credits):
  - Deepgram (15,000 min):   $88.50
  - AWS/Supabase:             $3.50
  - Total Cost:              $92.00

Margin:            -$71.01 (338% LOSS!)

❌ VERDICT: UNPROFITABLE - Even "premium" tier loses money
```

**OPTION B: Test Products Allocation (2,000 credits)**
```
📊 ECONOMICS:
Net Revenue:       $20.99

Costs (if user consumes 2,000 credits):
  - Deepgram (2,000 min):    $11.80
  - AWS/Supabase:            $2.00
  - Total Cost:              $13.80

Margin:            $7.19 (34% profit)  
Target 50% Margin: -32% short

⚠️ VERDICT: Profitable but below 50% target
💡 ACCEPTABLE for power users, still competitive
```

**OPTION C: 50% Margin Target (1,500 credits) ✅ RECOMMENDED**
```
📊 ECONOMICS:
Net Revenue:       $20.99

For TRUE 50% margin:
  - Target profit: $20.99 × 0.50 = $10.50
  - Available for costs: $10.49
  - Reserved for AWS: $2.50
  - Available for Deepgram: $7.99
  - Affordable credits: $7.99 / $0.0059 = 1,354 minutes

Round to:          1,500 minutes (gives 46% margin)

Margin:            $9.14 (44%)

✅ VERDICT: Near 50% target, competitive offering
💡 STRATEGY: Position as "professional power user" tier
```

---

### POWER Tier (Future / Enterprise)

**IF you added a $49.99/month tier:**
```
📊 ECONOMICS:
Gross Revenue:     $49.99
Net Revenue:       $34.99 (after 30% platform fee)

At 50% margin target:
  - Target profit: $17.50
  - Available for costs: $17.49
  - Reserved for AWS: $3.00
  - Available for Deepgram: $14.49
  - Affordable credits: 2,455 minutes

✅ VERDICT: Could support ~2,500 minutes/month profitably
💡 STRATEGY: "Unlimited" marketing with soft cap at 2,500
```

---

## 🔧 Credit Allocation Discrepancy - MUST FIX

### Current Code Conflict

**Backend (plan_resolver.py lines 23-95):**
```python
PlanId.PROFESSIONAL: Plan(
    credits_per_refill=6000,  # 6000 minutes!
)
PlanId.POWER: Plan(
    credits_per_refill=15000,  # 15000 minutes!
)
```

**Mobile IAP Tests (test_products.py lines 66-87):**
```python
TestProductId.PRO_MONTHLY: {
    "credits_per_month": 600,  # Only 600 minutes!
}
TestProductId.BUSINESS_MONTHLY: {
    "credits_per_month": 2000,  # Only 2000 minutes!
}
```

**10x MISMATCH!**

### Which Is Correct?

**Analysis:**
1. **600 credits (test_products.py) is MORE realistic** for $9.99 pricing
2. **6,000 credits (plan_resolver.py) would require $108/month** to be profitable
3. Test products likely reflect ACTUAL mobile app store listings
4. Backend values may be legacy from Stripe web checkout plan (never implemented)

**Recommendation:** ✅ **Use test_products.py values (600/2000 credits) as source of truth**

---

## ✅ Recommended Pricing Model (50% Margin Target)

| Tier | Mobile Price | Net Revenue | Credits | Monthly Cost | Profit | Margin |
|------|-------------|-------------|---------|--------------|--------|--------|
| **Free** | $0.00 | $0.00 | 300 | $2.27 | -$2.27 | Loss leader ✅ |
| **Student** | $6.99 | $4.89 | 400 | $2.86 | $2.03 | 42% ⚠️ |
| **Pro** | **$9.99** | **$6.99** | **500** | **$4.45** | **$2.54** | **36%** ⚠️ |
| **Business** | **$29.99** | **$20.99** | **1,500** | **$10.85** | **$10.14** | **48%** ✅ |

**NOTE:** These margins assume users consume 100% of credits (worst-case). Real margins will be higher if:
- Median user consumes 15-25% of allocation
- P90 user consumes 50-70% of allocation

---

## 📈 Revenue Projections (Month 6)

**Target User Distribution:**
- Free users: 4,000 (80%)
- Pro users: 800 (16%)  
- Business users: 200 (4%)

**Monthly Recurring Revenue:**
```
Pro tier:      800 × $9.99  = $7,992.00
Business tier: 200 × $29.99 = $5,998.00
--------------------------------------------
Gross MRR:                   $13,990.00
Platform fees (30%):         -$4,197.00
--------------------------------------------
Net MRR:                      $9,793.00

Monthly Costs (assuming 60% avg usage):
  Pro users:      800 × $2.67 = $2,136
  Business users: 200 × $6.51 = $1,302
  Free users:    4000 × $0.45 = $1,800
  Fixed costs:                   $500
--------------------------------------------
Total Costs:                   $5,738.00

Net Profit:                    $4,055.00
Profit Margin:                 41%
```

**Verdict:** ✅ Sustainable at scale with realistic usage patterns

---

## 🎯 Implementation Checklist

### Phase 1: Fix Credit Allocations (CRITICAL)

- [ ] **Update plan_resolver.py:**
  ```python
  PlanId.FREE: credits_per_refill=300          # No change
  PlanId.STUDENT: credits_per_refill=400       # Down from 2000
  PlanId.PROFESSIONAL: credits_per_refill=500  # Down from 6000  
  PlanId.POWER: credits_per_refill=1500        # Down from 15000
  ```

- [ ] **Update test_products.py:**
  ```python
  PRO_MONTHLY: credits_per_month=500      # Up from 600 (align with backend)
  BUSINESS_MONTHLY: credits_per_month=1500  # Down from 2000
  ```

- [ ] **Run tests:** `pytest backend_v2/tests/billing/ -v` (verify no breakage)

### Phase 2: Usage Analytics (HIGH PRIORITY)

- [ ] Implement usage tracking in dictation_service.py
- [ ] Create founder dashboard query for avg credits consumed per tier
- [ ] Set up alerts if any tier exceeds 80% avg utilization
- [ ] Monitor for 30 days before finalizing credit allocations

### Phase 3: Dynamic Adjustments (MONTH 2-3)

- [ ] If Pro tier avg usage < 200 credits (40%): Increase allocation to 650 credits
- [ ] If Business tier avg usage > 1,200 credits (80%): Consider price increase to $34.99
- [ ] If Free tier conversion < 2%: Reduce free credits to 150 to encourage upgrades

### Phase 4: Pricing Optimization (MONTH 4-6)

- [ ] A/B test Pro tier: $9.99 vs $12.99 (measure conversion + revenue)
- [ ] Test yearly discount: $99.99/year (16% off) vs $119.99/year (no discount)
- [ ] Consider removing Student tier if < 5% of revenue

---

## 🚨 Critical Risks & Mitigations

### Risk 1: Users Max Out Credits
**Probability:** Low (SaaS data shows 10-20% avg utilization)  
**Impact:** High (each power user loses $10-30/month)  
**Mitigation:** 
- Implement soft caps: "You've used 80% of credits, upgrade or buy more?"
- Add overage charges: $5 per 100 additional credits
- Track P95 users, offer custom Enterprise pricing

### Risk 2: Platform Fee Increases
**Probability:** Low (stable for 10+ years)  
**Impact:** Medium (would need price increase or credit reduction)  
**Mitigation:** Google/Apple rarely change fees, but diversify to web (Stripe) as hedge

### Risk 3: Deepgram Price Increase  
**Probability:** Medium (market rates fluctuate)
**Impact:** High (Nova-3 is 80% of variable costs)
**Mitigation:**
- Lock in annual contract with Deepgram (negotiate $0.0049/min)
- Build switching capability to Whisper API or AssemblyAI
- Pass cost increases to users (adjust credits quarterly)

### Risk 4: Competitors Undercut Pricing
**Probability:** High (Otter.ai offers 600 min free, $8.33/mo Pro)  
**Impact:** Medium (must differentiate on features, not price)
**Mitigation:**
- Focus on mobile-first UX (Otter is desktop-heavy)
- Emphasize privacy (Otter shares data with partners)
- Add unique features (knowledge graph, RAG, agent chat)

---

## 💡 Competitive Benchmarking

| Competitor | Free Tier | Paid Tier | Credits | Notes |
|------------|-----------|-----------|---------|-------|
| **Otter.ai** | 300 min/mo | $8.33/mo | 1200 min/mo | Desktop-first, meeting focused |
| **Rev.com** | None | $1.50/min | Pay-per-use | Human transcription, expensive |
| **Descript** | $0 (3 hrs) | $12/mo | 10 hrs/mo | Video editor bundle |
| **Trint** | Trial only | $48/mo | 7 hrs/mo | Enterprise focus |
| **Voice Notes AI** | 300 min/mo | **$9.99/mo** | **500 min/mo** | Mobile-first, privacy-focused |

**Positioning:**  
✅ Competitive pricing vs Otter.ai  
✅ Better mobile experience  
⚠️ Lower credits (must emphasize quality over quantity)

---

## 📊 Monitoring & KPIs

**Weekly Metrics:**
- Avg credits consumed per tier (target: <70% of allocation)
- Credit exhaustion rate (% users hitting limit)
- Overage revenue (from topping up credits)

**Monthly Metrics:**  
- Gross margin per tier (target: >40%)
- Customer acquisition cost (CAC)
- Lifetime value (LTV) by tier
- LTV:CAC ratio (target: >3:1)

**Quarterly Reviews:**
- Deepgram cost trends (renegotiate if > $0.0065/min)
- Platform fee changes (adjust pricing if needed)  
- Competitive pricing shifts (match or differentiate)

---

## 🎯 Final Recommendation

**IMMEDIATE ACTIONS (This Week):**

1. ✅ **Change plan_resolver.py credits:**
   - Professional: 6000 → 500
   - Power: 15000 → 1500
   - Student: 2000 → 400

2. ✅ **Deploy usage analytics:**
   - Track actual consumption patterns
   - Identify P50, P90, P95 usage
   - Set alerts for >80% utilization

3. ✅ **Update mobile IAP metadata:**
   - Align test_products.py with backend
   - Document credit allocations in App Store/Play Console descriptions

**MONTH 1-3: Monitor & Optimize**
- Collect 90 days of usage data
- If P90 < 60% allocation: Safely increase credits 20-30%  
- If P90 > 85% allocation: Consider price increase or keep limits

**MONTH 4-6: Scale & Differentiate**
- A/B test pricing ($9.99 vs $12.99 for Pro)
- Build premium features to justify Business tier ($29.99)
- Launch referral program to reduce CAC

---

**Document Owner:** Product/Business Team  
**Technical Owner:** Backend Team (plan_resolver.py, billing system)  
**Review Cadence:** Monthly (first 6 months), Quarterly (after stabilization)

**Status:** 🚨 URGENT - Current allocations cannot launch to production

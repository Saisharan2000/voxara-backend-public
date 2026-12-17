#!/usr/bin/env python3
"""
Credit Calibration Tool — Track 22.5

Compute credit rates, plan allocations, and break-even analysis from
provider cost inputs.  Run after any provider price change or quarterly
Phase 22.1 research cycle.

Usage:
    python backend_v2/tools/credit_calibrator.py \
      --deepgram 0.0059 \
      --openai-input 0.15 \
      --openai-output 0.60 \
      --ec2-monthly 30.00 \
      --platform-fee 0.30 \
      --target-margin 0.50 \
      --utilisation 0.70

All monetary values in USD.  Rates per:
  --deepgram      USD per minute of audio (Deepgram Nova-3)
  --openai-input  USD per 1 M input  tokens (GPT-4o-mini)
  --openai-output USD per 1 M output tokens (GPT-4o-mini)
  --ec2-monthly   Fixed EC2 / infra cost per month
  --platform-fee  Apple / Google store cut  (0.30 = 30 %)
  --target-margin Target net profit margin  (0.50 = 50 %)
  --utilisation   Expected EC2 utilisation  (0.70 = 70 %)
"""

import argparse
import math
import sys


# ── Constants ────────────────────────────────────────────────────────────────

CREDIT_VALUE_USD: float = 0.001           # 1 credit == $0.001
AVG_LLM_INPUT_TOKENS: int = 300           # rough tokens per user query
AVG_LLM_OUTPUT_TOKENS: int = 150          # rough tokens per answer
AVG_VOICE_AUDIO_SECS: float = 8.0         # avg voice-assistant utterance length
AVG_TTS_COST_MULTIPLIER: float = 0.40     # TTS ≈ 40 % of LLM cost (conservative)
SERVER_AUDIO_CAPACITY_MIN_PER_MONTH: int = 43_200  # 1 stream × 24 h × 30 d (minutes)

# Plan prices (USD/month at IAP after platform fee)
PLAN_PRICES_USD: dict = {
    "FREE":       0.00,
    "STUDENT":    6.99,
    "PROFESSIONAL": 9.99,
    "BUSINESS":  29.99,
}

# Current hardcoded constants in credit_estimator.py (for comparison)
CURRENT_STT_RATE = 12
CURRENT_LLM_RATE = 2
CURRENT_VOICE_RATE = 3
CURRENT_ALLOCATIONS = {
    "FREE": 240,
    "STUDENT": 2_745,
    "PROFESSIONAL": 5_796,
    "BUSINESS": 23_232,
}


# ── Calculation helpers ───────────────────────────────────────────────────────

def compute_stt_rate(deepgram_per_min: float, target_margin: float) -> tuple[int, float, float]:
    """
    Compute credits-per-minute for STT.

    Returns:
        (credits_per_min, cost_per_min, implied_margin_pct)
    """
    # Revenue per minute must cover cost with desired margin:
    #   revenue = cost / (1 - target_margin)
    #   credits = revenue / CREDIT_VALUE_USD
    credits_f = deepgram_per_min / (CREDIT_VALUE_USD * (1.0 - target_margin))
    credits = max(1, math.ceil(credits_f))
    revenue_per_min = credits * CREDIT_VALUE_USD
    implied_margin = (revenue_per_min - deepgram_per_min) / revenue_per_min
    return credits, deepgram_per_min, implied_margin


def compute_llm_rate(
    openai_input_per_mtok: float,
    openai_output_per_mtok: float,
    target_margin: float,
) -> tuple[int, float, float]:
    """
    Compute credits-per-query for LLM.

    Returns:
        (credits_per_query, cost_per_query, implied_margin_pct)
    """
    cost_per_query = (
        (AVG_LLM_INPUT_TOKENS  * openai_input_per_mtok  / 1_000_000)
        + (AVG_LLM_OUTPUT_TOKENS * openai_output_per_mtok / 1_000_000)
    )
    credits_f = cost_per_query / (CREDIT_VALUE_USD * (1.0 - target_margin))
    credits = max(1, math.ceil(credits_f))
    revenue = credits * CREDIT_VALUE_USD
    implied_margin = (revenue - cost_per_query) / revenue
    return credits, cost_per_query, implied_margin


def compute_voice_rate(
    deepgram_per_min: float,
    openai_input_per_mtok: float,
    openai_output_per_mtok: float,
    target_margin: float,
) -> tuple[int, float, float]:
    """
    Compute credits-per-utterance for voice-assistant (STT + LLM + TTS bundle).

    Returns:
        (credits_per_utterance, cost_per_utterance, implied_margin_pct)
    """
    stt_cost = deepgram_per_min * (AVG_VOICE_AUDIO_SECS / 60.0)
    llm_cost = (
        (AVG_LLM_INPUT_TOKENS  * openai_input_per_mtok  / 1_000_000)
        + (AVG_LLM_OUTPUT_TOKENS * openai_output_per_mtok / 1_000_000)
    )
    tts_cost = llm_cost * AVG_TTS_COST_MULTIPLIER
    cost_per_utterance = stt_cost + llm_cost + tts_cost
    credits_f = cost_per_utterance / (CREDIT_VALUE_USD * (1.0 - target_margin))
    credits = max(1, math.ceil(credits_f))
    revenue = credits * CREDIT_VALUE_USD
    implied_margin = (revenue - cost_per_utterance) / revenue
    return credits, cost_per_utterance, implied_margin


def compute_ec2_overhead_per_min(
    ec2_monthly: float,
    utilisation: float,
) -> float:
    """Return EC2 overhead cost attributed to each billable audio minute."""
    billable_minutes = SERVER_AUDIO_CAPACITY_MIN_PER_MONTH * utilisation
    if billable_minutes == 0:
        return 0.0
    return ec2_monthly / billable_minutes


def compute_plan_allocations(
    platform_fee: float,
    target_margin: float,
    stt_rate: int,
) -> dict:
    """
    Compute monthly credit allocations that are self-funding at target margin
    for each IAP price tier.

    FREE plan gets a fixed small allotment (not revenue-derived).
    """
    allocations = {"FREE": CURRENT_ALLOCATIONS["FREE"]}  # Free stays constant
    for plan, price_usd in PLAN_PRICES_USD.items():
        if plan == "FREE":
            continue
        net_revenue = price_usd * (1.0 - platform_fee)
        # Give (1 - target_margin) fraction as usage budget
        usage_budget_usd = net_revenue * (1.0 - target_margin)
        credits = math.floor(usage_budget_usd / CREDIT_VALUE_USD)
        allocations[plan] = max(1, credits)
    return allocations


def compute_break_even(
    plans: dict,
    stt_rate: int,
    llm_rate: int,
    deepgram_per_min: float,
    llm_cost_per_query: float,
    platform_fee: float,
) -> dict:
    """
    Compute break-even minutes/queries per plan for STT-only and chat-only usage.

    Returns mapping of plan → {stt_break_even_min, chat_break_even_queries, blended_utx_break_even}
    """
    results = {}
    for plan, price_usd in PLAN_PRICES_USD.items():
        monthly_credits = plans.get(plan, CURRENT_ALLOCATIONS.get(plan, 0))
        net_revenue = price_usd * (1.0 - platform_fee)

        # STT-only: all credits spent on audio
        stt_minutes = monthly_credits / stt_rate if stt_rate > 0 else 0
        stt_cost = stt_minutes * deepgram_per_min
        stt_margin = (net_revenue - stt_cost) / net_revenue if net_revenue > 0 else 0.0

        # Chat-only: all credits spent on LLM queries
        chat_queries = monthly_credits / llm_rate if llm_rate > 0 else 0
        chat_cost = chat_queries * llm_cost_per_query
        chat_margin = (net_revenue - chat_cost) / net_revenue if net_revenue > 0 else 0.0

        # Blended 70 % STT / 30 % chat
        blended_credits_stt  = monthly_credits * 0.70
        blended_credits_chat = monthly_credits * 0.30
        blended_stt_min  = blended_credits_stt  / stt_rate  if stt_rate  > 0 else 0
        blended_chat_q   = blended_credits_chat / llm_rate  if llm_rate  > 0 else 0
        blended_cost     = (blended_stt_min * deepgram_per_min) + (blended_chat_q * llm_cost_per_query)
        blended_margin   = (net_revenue - blended_cost) / net_revenue if net_revenue > 0 else 0.0

        results[plan] = {
            "stt_minutes":     stt_minutes,
            "stt_margin":      stt_margin,
            "chat_queries":    chat_queries,
            "chat_margin":     chat_margin,
            "blended_stt_min": blended_stt_min,
            "blended_chat_q":  blended_chat_q,
            "blended_margin":  blended_margin,
        }
    return results


# ── Formatting helpers ────────────────────────────────────────────────────────

def _pct(v: float) -> str:
    return f"{v * 100:6.1f} %"


def _delta(computed: int, current: int) -> str:
    if computed == current:
        return "  (matches current)"
    diff = computed - current
    return f"  (current={current}, delta={'+' if diff > 0 else ''}{diff})"


# ── Main ──────────────────────────────────────────────────────────────────────

def run(args: argparse.Namespace) -> None:
    # ── Compute rates ─────────────────────────────────────────────────────────
    stt_rate,   stt_cost,   stt_margin   = compute_stt_rate(args.deepgram, args.target_margin)
    llm_rate,   llm_cost,   llm_margin   = compute_llm_rate(args.openai_input, args.openai_output, args.target_margin)
    voice_rate, voice_cost, voice_margin = compute_voice_rate(args.deepgram, args.openai_input, args.openai_output, args.target_margin)
    ec2_ovhd = compute_ec2_overhead_per_min(args.ec2_monthly, args.utilisation)

    # ── Compute plan allocations ──────────────────────────────────────────────
    allocations = compute_plan_allocations(args.platform_fee, args.target_margin, stt_rate)

    # ── Compute break-even ────────────────────────────────────────────────────
    bev = compute_break_even(
        allocations, stt_rate, llm_rate,
        args.deepgram, llm_cost, args.platform_fee,
    )

    # ────────────────────────────────────────────────────────────────────────
    # OUTPUT
    # ────────────────────────────────────────────────────────────────────────
    sep = "=" * 68

    # ── SECTION 1: CREDIT RATES ───────────────────────────────────────────────
    print(sep)
    print("  CREDIT RATES")
    print(sep)
    print(f"  1 credit = ${CREDIT_VALUE_USD:.4f} USD (fixed monetary unit)")
    print()
    print(f"  STT  (speech-to-text, per minute of audio)")
    print(f"    Provider cost : ${args.deepgram:.6f}/min  (Deepgram Nova-3)")
    print(f"    EC2 overhead  : ${ec2_ovhd:.6f}/min  (at {args.utilisation*100:.0f}% utilisation)")
    print(f"    Computed rate : {stt_rate} credits/min{_delta(stt_rate, CURRENT_STT_RATE)}")
    print(f"    Implied margin: {_pct(stt_margin)}")
    print()
    print(f"  LLM  (document Q&A / knowledge agent, per query)")
    print(f"    Avg tokens    : {AVG_LLM_INPUT_TOKENS} in / {AVG_LLM_OUTPUT_TOKENS} out")
    print(f"    Provider cost : ${llm_cost:.6f}/query  (GPT-4o-mini)")
    print(f"    Computed rate : {llm_rate} credits/query{_delta(llm_rate, CURRENT_LLM_RATE)}")
    print(f"    Implied margin: {_pct(llm_margin)}")
    print()
    print(f"  VOICE  (voice-assistant round-trip: STT + LLM + TTS, per utterance)")
    print(f"    Avg audio     : {AVG_VOICE_AUDIO_SECS:.1f} s  |  TTS multiplier: {AVG_TTS_COST_MULTIPLIER:.2f}× LLM cost")
    print(f"    Provider cost : ${voice_cost:.6f}/utterance")
    print(f"    Computed rate : {voice_rate} credits/utterance{_delta(voice_rate, CURRENT_VOICE_RATE)}")
    print(f"    Implied margin: {_pct(voice_margin)}")

    # ── SECTION 2: PLAN ALLOCATIONS ───────────────────────────────────────────
    print()
    print(sep)
    print("  PLAN ALLOCATIONS  (monthly credits per subscription tier)")
    print(sep)
    header = f"  {'Plan':<14} {'IAP Price':>10} {'Net Rev':>9} {'Credits':>9} {'Current':>9}  {'Note'}"
    print(header)
    print("  " + "-" * 64)
    for plan, price in PLAN_PRICES_USD.items():
        net_rev = price * (1.0 - args.platform_fee)
        alloc   = allocations.get(plan, 0)
        current = CURRENT_ALLOCATIONS.get(plan, "—")
        match   = "✓ match" if alloc == current else f"delta {alloc - current:+d}"
        print(
            f"  {plan:<14} ${price:>8.2f}  ${net_rev:>7.2f}  {alloc:>9,}  {current:>9,}  {match}"
        )
    print()
    print(f"  Platform fee applied: {args.platform_fee*100:.0f}%")
    print(f"  Usage budget fraction: {(1-args.target_margin)*100:.0f}% of net revenue")

    # ── SECTION 3: BREAK-EVEN ANALYSIS ───────────────────────────────────────
    print()
    print(sep)
    print("  BREAK-EVEN ANALYSIS")
    print(sep)

    for plan, b in bev.items():
        price = PLAN_PRICES_USD[plan]
        net   = price * (1.0 - args.platform_fee)
        print(f"\n  {plan}  (IAP ${price:.2f} → net ${net:.2f}/mo)")
        if price == 0:
            print(f"    Free tier — no revenue; margin metrics N/A")
            continue
        print(f"    STT-only:   {b['stt_minutes']:8.1f} min/mo  →  margin {_pct(b['stt_margin'])}")
        print(f"    Chat-only:  {b['chat_queries']:8.1f} qry/mo  →  margin {_pct(b['chat_margin'])}")
        print(f"    Blended (70/30): {b['blended_stt_min']:.1f} min + {b['blended_chat_q']:.1f} qry  →  margin {_pct(b['blended_margin'])}")

    print()
    print(sep)
    print("  Run 'python backend_v2/tools/credit_calibrator.py --help' for all options.")
    print(sep)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Voice Notes AI — credit rate calibration tool",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--deepgram",       type=float, required=True,  help="Deepgram cost per minute of audio (USD)")
    parser.add_argument("--openai-input",   type=float, required=True,  help="OpenAI input token cost per 1M tokens (USD)")
    parser.add_argument("--openai-output",  type=float, required=True,  help="OpenAI output token cost per 1M tokens (USD)")
    parser.add_argument("--ec2-monthly",    type=float, default=30.00,  help="EC2/infra fixed cost per month (USD)")
    parser.add_argument("--platform-fee",   type=float, default=0.30,   help="App store platform fee fraction (0.30 = 30%%)")
    parser.add_argument("--target-margin",  type=float, default=0.50,   help="Target net profit margin (0.50 = 50%%)")
    parser.add_argument("--utilisation",    type=float, default=0.70,   help="Expected server utilisation fraction (0.70 = 70%%)")

    args = parser.parse_args()

    # Validate inputs
    for name, val in [
        ("--deepgram", args.deepgram),
        ("--openai-input", args.openai_input),
        ("--openai-output", args.openai_output),
        ("--ec2-monthly", args.ec2_monthly),
    ]:
        if val < 0:
            parser.error(f"{name} must be non-negative")

    for name, val in [
        ("--platform-fee",  args.platform_fee),
        ("--target-margin", args.target_margin),
        ("--utilisation",   args.utilisation),
    ]:
        if not (0.0 <= val < 1.0):
            parser.error(f"{name} must be in range [0, 1)")

    run(args)


if __name__ == "__main__":
    main()

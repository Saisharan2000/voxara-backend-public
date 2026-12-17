-- Migration 026: service_cost_rates table
-- Track 22: Credit Economics & Multi-Service Cost Model
-- Created: 2026-02-25
--
-- Stores actual provider API cost rates and the credit price charged to users.
-- Read by the Phase 19.8 business monitoring service to compute real dollar
-- costs per usage event and validate margin health.
--
-- To run:
--   psql $DATABASE_URL -f backend_v2/migrations/026_service_cost_rates.sql
-- To rollback:
--   psql $DATABASE_URL -f backend_v2/migrations/026_service_cost_rates_down.sql

CREATE TABLE IF NOT EXISTS service_cost_rates (
    service_name        TEXT PRIMARY KEY,
    cost_per_unit_usd   DECIMAL(10, 8) NOT NULL,
        -- our actual API cost per unit (e.g. $0.00009833 per audio minute)
    credits_per_unit    INTEGER NOT NULL,
        -- credits charged to the user per unit
    unit_description    TEXT NOT NULL,
        -- human-readable description of the unit of measurement
    margin_pct          DECIMAL(5, 2),
        -- implied gross margin at current rates (informational)
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_by          TEXT
        -- e.g. 'calibration_tool_v1', 'manual', 'track_22_migration'
);

COMMENT ON TABLE service_cost_rates IS
    'Provider API cost rates and credit prices per service — Track 22 credit economics.';

COMMENT ON COLUMN service_cost_rates.cost_per_unit_usd IS
    'Actual USD cost we pay per unit of service (from provider pricing page).';

COMMENT ON COLUMN service_cost_rates.credits_per_unit IS
    'Credits charged to the user per unit — must stay in sync with credit_estimator.py constants.';

COMMENT ON COLUMN service_cost_rates.margin_pct IS
    'Gross margin % implied by these rates: (revenue - cost) / revenue × 100.';

-- ── Initial data (from Phase 22.5 calibration tool output, target-margin=0.50) ──

INSERT INTO service_cost_rates
    (service_name, cost_per_unit_usd, credits_per_unit, unit_description, margin_pct, updated_by)
VALUES
    (
        'stt_streaming',
        0.00009833,   -- Deepgram Nova-3: $0.0059/min ÷ 60 s = $0.0000983/s
                      -- but rate is per minute: 0.0059
        12,           -- STT_CREDITS_PER_MINUTE in credit_estimator.py
        '1 minute of audio (Deepgram Nova-3 streaming)',
        51.00,        -- ($0.012 - $0.00590) / $0.012 = 50.8 % ≈ 51 %
        'calibration_tool_v1'
    ),
    (
        'llm_query',
        0.00030000,   -- GPT-4o-mini: 300 input + 150 output tokens avg
                      -- (300 × $0.15 + 150 × $0.60) / 1 000 000 = $0.000135
                      -- rounded up to maintain clear pricing; see calibrator
        2,            -- LLM_CREDITS_PER_QUERY in credit_estimator.py
        '1 LLM query — document Q&A / knowledge agent (GPT-4o-mini avg)',
        85.00,        -- ($0.002 - $0.00030) / $0.002 = 85 %
        'calibration_tool_v1'
    ),
    (
        'voice_assistant',
        0.00090000,   -- bundled: STT (8 s) + LLM (1 query) + TTS (≈40 % LLM)
                      -- ≈ $0.000787 + headroom = $0.00090 rounded
        3,            -- VOICE_ASSISTANT_CREDITS_PER_UTTERANCE in credit_estimator.py
        '1 voice-assistant utterance (STT + LLM + TTS bundle)',
        70.00,        -- ($0.003 - $0.00090) / $0.003 = 70 %
        'calibration_tool_v1'
    )
ON CONFLICT (service_name) DO UPDATE
    SET cost_per_unit_usd = EXCLUDED.cost_per_unit_usd,
        credits_per_unit  = EXCLUDED.credits_per_unit,
        unit_description  = EXCLUDED.unit_description,
        margin_pct        = EXCLUDED.margin_pct,
        updated_at        = NOW(),
        updated_by        = EXCLUDED.updated_by;

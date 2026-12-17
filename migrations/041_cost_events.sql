-- Track 43 Phase 5: Cost event tracking table
-- Fire-and-forget cost event emission for Deepgram, Groq, Anthropic, AWS S3.
-- Founder-only dashboard reads aggregated totals.

CREATE TABLE IF NOT EXISTS cost_events (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID REFERENCES users(id) ON DELETE SET NULL,
    provider    TEXT NOT NULL,  -- 'deepgram', 'groq', 'anthropic', 's3'
    model       TEXT,           -- e.g. 'llama-3.3-70b-versatile', 'claude-haiku-4-5-20241022'
    operation   TEXT NOT NULL,  -- 'stt', 'llm_query', 'llm_correction', 'storage_put'
    units       REAL NOT NULL DEFAULT 0,  -- seconds (STT), tokens (LLM), bytes (S3)
    unit_type   TEXT NOT NULL DEFAULT 'tokens',  -- 'seconds', 'tokens', 'bytes'
    cost_usd    REAL NOT NULL DEFAULT 0,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_cost_events_created ON cost_events(created_at);
CREATE INDEX IF NOT EXISTS idx_cost_events_provider ON cost_events(provider, created_at);

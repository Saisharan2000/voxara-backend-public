-- 053: context layer v0 store (follow-up engine) — provenance + sensitivity first-class; DEV applied; prod is a separate founder-gated step.
--
-- The v0 store for the follow-up engine / context graph. Three linked tables:
--   1. context_messages — append-only conversation, the source of truth.
--   2. context_nodes    — distilled graph nodes (Person/Topic/Fact/Take/Source/Action).
--   3. context_edges    — typed temporal edges between nodes.
--
-- Design intent: SCHEMA.md + directives/founding_context/context_layer_dev_notes.md.
-- Provenance is enforced at write by construction: every node/edge requires >= 1
-- linked message id (CHECK on array length). Sensitivity is stored first-class from
-- day one so the membrane / scope-gating is true-by-construction when added later.
--
-- New tables -> follows the CLAUDE.md migration rule: explicit GRANTs + RLS.
-- RLS matches the codebase auth->users pattern: user_id is the internal public.users.id,
-- resolved from the JWT via supabase_user_id = auth.uid(). service_role gets full access.
-- Idempotent (IF NOT EXISTS / DROP POLICY IF EXISTS). pgvector(384) on node embeddings
-- to match the live embedding service (all-MiniLM-L6-v2, 384-dim — see migration 018).

-- ============================================================================
-- EXTENSION (pgvector — already used codebase-wide; idempotent)
-- ============================================================================
CREATE EXTENSION IF NOT EXISTS vector;

-- ============================================================================
-- 1. context_messages — append-only conversation (source of truth)
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.context_messages (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    role        TEXT NOT NULL,                 -- user / lexi
    text        TEXT NOT NULL,
    source      TEXT NOT NULL DEFAULT 'voice', -- voice / gmail / calendar / browser
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT context_messages_role_valid
        CHECK (role IN ('user', 'lexi')),
    CONSTRAINT context_messages_source_valid
        CHECK (source IN ('voice', 'gmail', 'calendar', 'browser'))
);

CREATE INDEX IF NOT EXISTS idx_context_messages_user_id
    ON public.context_messages(user_id);
CREATE INDEX IF NOT EXISTS idx_context_messages_user_created
    ON public.context_messages(user_id, created_at DESC);

-- GRANTs (CLAUDE.md migration rule)
GRANT SELECT, INSERT, UPDATE, DELETE ON public.context_messages TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.context_messages TO service_role;

-- RLS — user can access only their own rows (user_id = internal users.id)
ALTER TABLE public.context_messages ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS context_messages_user_select ON public.context_messages;
CREATE POLICY context_messages_user_select ON public.context_messages
    FOR SELECT TO authenticated
    USING (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()));

DROP POLICY IF EXISTS context_messages_user_insert ON public.context_messages;
CREATE POLICY context_messages_user_insert ON public.context_messages
    FOR INSERT TO authenticated
    WITH CHECK (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()));

DROP POLICY IF EXISTS context_messages_user_update ON public.context_messages;
CREATE POLICY context_messages_user_update ON public.context_messages
    FOR UPDATE TO authenticated
    USING (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()))
    WITH CHECK (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()));

DROP POLICY IF EXISTS context_messages_user_delete ON public.context_messages;
CREATE POLICY context_messages_user_delete ON public.context_messages
    FOR DELETE TO authenticated
    USING (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()));

-- service_role full access (admin client bypasses the per-user policies)
DROP POLICY IF EXISTS context_messages_service_all ON public.context_messages;
CREATE POLICY context_messages_service_all ON public.context_messages
    FOR ALL TO service_role
    USING (true) WITH CHECK (true);

-- ============================================================================
-- 2. context_nodes — distilled graph nodes
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.context_nodes (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    type         TEXT NOT NULL,                  -- Person / Topic / Fact / Take / Source / Action
    label        TEXT,
    value        TEXT,
    -- provenance: message id(s) the node derives from — REQUIRED (no node without a linked message)
    provenance   UUID[] NOT NULL,
    sensitivity  TEXT NOT NULL DEFAULT 'low',    -- low / med / high
    valid_from   TIMESTAMPTZ,
    valid_to     TIMESTAMPTZ,
    salience     REAL DEFAULT 0,
    confidence   TEXT DEFAULT 'auto',            -- auto / user-confirmed
    sources      TEXT[] DEFAULT '{}',            -- voice / gmail / calendar / browser
    embedding    VECTOR(384),
    topic_label  TEXT,
    entity       TEXT,
    status       TEXT DEFAULT 'open',            -- open / complete / opted_out / dormant (follow-up thread state)
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT context_nodes_provenance_required
        CHECK (array_length(provenance, 1) >= 1),
    CONSTRAINT context_nodes_type_valid
        CHECK (type IN ('Person', 'Topic', 'Fact', 'Take', 'Source', 'Action')),
    CONSTRAINT context_nodes_sensitivity_valid
        CHECK (sensitivity IN ('low', 'med', 'high')),
    CONSTRAINT context_nodes_confidence_valid
        CHECK (confidence IN ('auto', 'user-confirmed')),
    CONSTRAINT context_nodes_status_valid
        CHECK (status IN ('open', 'complete', 'opted_out', 'dormant'))
);

CREATE INDEX IF NOT EXISTS idx_context_nodes_user_id
    ON public.context_nodes(user_id);
CREATE INDEX IF NOT EXISTS idx_context_nodes_user_status
    ON public.context_nodes(user_id, status);
CREATE INDEX IF NOT EXISTS idx_context_nodes_user_entity
    ON public.context_nodes(user_id, entity);

-- pgvector similarity index (ivfflat + cosine, matching the codebase convention)
CREATE INDEX IF NOT EXISTS idx_context_nodes_embedding
    ON public.context_nodes
    USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 100);

-- GRANTs (CLAUDE.md migration rule)
GRANT SELECT, INSERT, UPDATE, DELETE ON public.context_nodes TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.context_nodes TO service_role;

-- RLS
ALTER TABLE public.context_nodes ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS context_nodes_user_select ON public.context_nodes;
CREATE POLICY context_nodes_user_select ON public.context_nodes
    FOR SELECT TO authenticated
    USING (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()));

DROP POLICY IF EXISTS context_nodes_user_insert ON public.context_nodes;
CREATE POLICY context_nodes_user_insert ON public.context_nodes
    FOR INSERT TO authenticated
    WITH CHECK (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()));

DROP POLICY IF EXISTS context_nodes_user_update ON public.context_nodes;
CREATE POLICY context_nodes_user_update ON public.context_nodes
    FOR UPDATE TO authenticated
    USING (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()))
    WITH CHECK (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()));

DROP POLICY IF EXISTS context_nodes_user_delete ON public.context_nodes;
CREATE POLICY context_nodes_user_delete ON public.context_nodes
    FOR DELETE TO authenticated
    USING (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()));

DROP POLICY IF EXISTS context_nodes_service_all ON public.context_nodes;
CREATE POLICY context_nodes_service_all ON public.context_nodes
    FOR ALL TO service_role
    USING (true) WITH CHECK (true);

-- ============================================================================
-- 3. context_edges — typed temporal edges
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.context_edges (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    type        TEXT NOT NULL,  -- sent / about / has-fact / concerns / derived-from / led-to
    from_node   UUID NOT NULL REFERENCES public.context_nodes(id) ON DELETE CASCADE,
    to_node     UUID NOT NULL REFERENCES public.context_nodes(id) ON DELETE CASCADE,
    provenance  UUID[] NOT NULL,
    t           TIMESTAMPTZ DEFAULT NOW(),
    confidence  REAL DEFAULT 0.5,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT context_edges_provenance_required
        CHECK (array_length(provenance, 1) >= 1),
    CONSTRAINT context_edges_type_valid
        CHECK (type IN ('sent', 'about', 'has-fact', 'concerns', 'derived-from', 'led-to'))
);

CREATE INDEX IF NOT EXISTS idx_context_edges_user_id
    ON public.context_edges(user_id);
CREATE INDEX IF NOT EXISTS idx_context_edges_from_node
    ON public.context_edges(from_node);
CREATE INDEX IF NOT EXISTS idx_context_edges_to_node
    ON public.context_edges(to_node);

-- GRANTs (CLAUDE.md migration rule)
GRANT SELECT, INSERT, UPDATE, DELETE ON public.context_edges TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.context_edges TO service_role;

-- RLS
ALTER TABLE public.context_edges ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS context_edges_user_select ON public.context_edges;
CREATE POLICY context_edges_user_select ON public.context_edges
    FOR SELECT TO authenticated
    USING (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()));

DROP POLICY IF EXISTS context_edges_user_insert ON public.context_edges;
CREATE POLICY context_edges_user_insert ON public.context_edges
    FOR INSERT TO authenticated
    WITH CHECK (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()));

DROP POLICY IF EXISTS context_edges_user_update ON public.context_edges;
CREATE POLICY context_edges_user_update ON public.context_edges
    FOR UPDATE TO authenticated
    USING (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()))
    WITH CHECK (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()));

DROP POLICY IF EXISTS context_edges_user_delete ON public.context_edges;
CREATE POLICY context_edges_user_delete ON public.context_edges
    FOR DELETE TO authenticated
    USING (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()));

DROP POLICY IF EXISTS context_edges_service_all ON public.context_edges;
CREATE POLICY context_edges_service_all ON public.context_edges
    FOR ALL TO service_role
    USING (true) WITH CHECK (true);

-- ============================================================================
-- TRIGGER: keep context_nodes.updated_at fresh (reuses codebase helper)
-- ============================================================================
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS context_nodes_updated_at ON public.context_nodes;
CREATE TRIGGER context_nodes_updated_at
    BEFORE UPDATE ON public.context_nodes
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- ============================================================================
-- COMMENTS
-- ============================================================================
COMMENT ON TABLE public.context_messages IS 'Context layer v0: append-only conversation, the source of truth (graph provenance references these ids).';
COMMENT ON TABLE public.context_nodes IS 'Context layer v0: distilled graph nodes. provenance[] required (>=1 message id) — no node without a linked message.';
COMMENT ON TABLE public.context_edges IS 'Context layer v0: typed temporal edges between context_nodes. provenance[] required (>=1 message id).';
COMMENT ON COLUMN public.context_nodes.sensitivity IS 'low/med/high — first-class scope gating for the future membrane.';
COMMENT ON COLUMN public.context_nodes.status IS 'Gap-filling follow-up thread state: open/complete/opted_out/dormant.';
COMMENT ON COLUMN public.context_nodes.embedding IS 'Vector embedding for entity resolution + GraphRAG (384-dim, all-MiniLM-L6-v2 — matches knowledge_nodes per migration 018).';

-- ============================================================================
-- VERIFICATION
-- ============================================================================
DO $$
BEGIN
    IF (SELECT count(*) FROM information_schema.tables
        WHERE table_schema = 'public'
          AND table_name IN ('context_messages', 'context_nodes', 'context_edges')) = 3 THEN
        RAISE NOTICE 'Migration 053 complete: context_messages, context_nodes, context_edges created';
    END IF;
END$$;

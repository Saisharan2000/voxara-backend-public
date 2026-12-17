-- 053 — Mailing-list opt-in subscribers (CP2 growth lever).
--
-- Users opt into a mailing list and receive +50 Lexi questions/month while
-- subscribed (the bonus is computed in api/routers/lexi.py from this row's
-- opted_in_at IS NOT NULL AND unsubscribed_at IS NULL state — see _consume_lexi_quota).
--
-- Storage notes:
--   • email is PII (NOT note content) → it lives in this restricted table, never
--     in knowledge_nodes / transcripts, and stays OUTSIDE the per-note encryption.
--   • user_id is the INTERNAL public.users.id (NOT the auth uid). RLS therefore
--     joins to users.supabase_user_id = auth.uid() (same pattern as 010_knowledge_nodes),
--     so a user can only see / modify their OWN row.
--   • Reads for the future send-job are service_role ONLY (no authenticated SELECT
--     of other users; the owner-SELECT policy below is scoped to the caller's own row).
--   • One row per user (unique index on user_id) → POST upserts.
--   • Double-opt-in confirmation email is DEFERRED to v2.0 email infra; the +50 is
--     granted immediately on in-app opt-in (double_opt_in_confirmed stays false for now).
--
-- DEV-ONLY for now. Applied to DEV (wlreivmyiytittqbaius) via Supabase MCP.
-- PROD apply is a SEPARATE, founder-gated step (additive new table; prod-safe).
-- Idempotent (IF NOT EXISTS / DROP POLICY IF EXISTS).

CREATE TABLE IF NOT EXISTS public.mailing_list_subscribers (
    id                      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 UUID        NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    email                   TEXT        NOT NULL,
    opted_in_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    unsubscribed_at         TIMESTAMPTZ,
    double_opt_in_confirmed BOOLEAN     NOT NULL DEFAULT FALSE,
    created_at              TIMESTAMPTZ DEFAULT now(),
    updated_at              TIMESTAMPTZ DEFAULT now()
);

-- One row per user (POST /mailing-list/subscribe upserts on this).
CREATE UNIQUE INDEX IF NOT EXISTS idx_mailing_list_subscribers_user_id
    ON public.mailing_list_subscribers (user_id);

-- Send-job query: active subscribers (opted in, not unsubscribed), recent first.
CREATE INDEX IF NOT EXISTS idx_mailing_list_subscribers_active
    ON public.mailing_list_subscribers (opted_in_at DESC)
    WHERE unsubscribed_at IS NULL;

-- ============================================================================
-- GRANTs (CLAUDE.md migration rule — required for the Data API / PostgREST)
-- ============================================================================
GRANT SELECT, INSERT, UPDATE, DELETE ON public.mailing_list_subscribers TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.mailing_list_subscribers TO service_role;

-- ============================================================================
-- ROW LEVEL SECURITY
-- ============================================================================
ALTER TABLE public.mailing_list_subscribers ENABLE ROW LEVEL SECURITY;

-- A user may SELECT only their OWN row. user_id is the internal users.id, so we
-- join to users.supabase_user_id = auth.uid() (NOT auth.uid() = user_id directly).
-- The future send-job uses the service_role key, which bypasses RLS — so bulk
-- subscriber reads are service_role-only, never available to authenticated users.
DROP POLICY IF EXISTS mailing_list_subscribers_select_own ON public.mailing_list_subscribers;
CREATE POLICY mailing_list_subscribers_select_own
    ON public.mailing_list_subscribers FOR SELECT TO authenticated
    USING (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()));

DROP POLICY IF EXISTS mailing_list_subscribers_insert_own ON public.mailing_list_subscribers;
CREATE POLICY mailing_list_subscribers_insert_own
    ON public.mailing_list_subscribers FOR INSERT TO authenticated
    WITH CHECK (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()));

DROP POLICY IF EXISTS mailing_list_subscribers_update_own ON public.mailing_list_subscribers;
CREATE POLICY mailing_list_subscribers_update_own
    ON public.mailing_list_subscribers FOR UPDATE TO authenticated
    USING (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()))
    WITH CHECK (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()));

DROP POLICY IF EXISTS mailing_list_subscribers_delete_own ON public.mailing_list_subscribers;
CREATE POLICY mailing_list_subscribers_delete_own
    ON public.mailing_list_subscribers FOR DELETE TO authenticated
    USING (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()));

-- service_role bypasses RLS by default — no explicit policy needed for the send-job.

-- ============================================================================
-- TRIGGER: keep updated_at fresh (reuses update_updated_at_column from 010)
-- ============================================================================
DROP TRIGGER IF EXISTS mailing_list_subscribers_updated_at ON public.mailing_list_subscribers;
CREATE TRIGGER mailing_list_subscribers_updated_at
    BEFORE UPDATE ON public.mailing_list_subscribers
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

COMMENT ON TABLE public.mailing_list_subscribers IS
    'CP2 mailing-list opt-in. user_id = internal users.id. Active subscriber (opted_in_at set AND unsubscribed_at NULL) grants +50 Lexi/month. email is PII, stored unencrypted here only.';

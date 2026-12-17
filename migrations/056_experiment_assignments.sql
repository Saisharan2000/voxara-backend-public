-- 056: experiment_assignments — deterministic, stable A/B cohort assignment.
--
-- A modular, reusable table for any experiment (keyed by experiment_key). The
-- FIRST consumer is the follow-up engine A/B test:
--   experiment_key = 'followup_engine_v0', 50/50 split:
--     treatment → gets the follow-up engine (_reflect_via_engine path),
--     control   → keeps the EXISTING one-shot reflect (status quo holdout).
-- Isolates the engine's INCREMENTAL retention lift over the shipped behavior.
--
-- Assignment is deterministic + STABLE per (user, experiment): once a row exists
-- it is never reassigned, so a user can never flip arms (D1/D7 stay clean). The
-- assignment service (api/services/experiments.py) computes the cohort from a
-- stable hash of f"{experiment_key}:{user_id}" (even/odd → ~50/50) and persists
-- it; the row is the source of truth from then on.
--
-- New table -> follows the CLAUDE.md migration rule: explicit GRANTs + RLS.
-- RLS matches the codebase auth->users pattern: user_id is the INTERNAL
-- public.users.id, resolved from the JWT via supabase_user_id = auth.uid().
--   - authenticated: READ-OWN only (the client cannot see/bias on its arm beyond
--     its own row, and cannot insert/update — assignment is server-side only).
--   - service_role: FULL access (the assignment service uses the admin client).
-- Idempotent (IF NOT EXISTS / DROP POLICY IF EXISTS).
--
-- ENVIRONMENT NOTE:
--   DEV  (wlreivmyiytittqbaius): APPLIED via this migration.
--   PROD (eqfrzlxwhqiayawvamdy): NOT applied here. Additive/allowed (new table),
--     but PROD apply is a SEPARATE, FOUNDER-GATED step. The founder runs it.
-- ============================================================================

-- ============================================================================
-- TABLE: experiment_assignments
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.experiment_assignments (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    experiment_key  TEXT NOT NULL,
    cohort          TEXT NOT NULL,
    assigned_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT experiment_assignments_cohort_valid
        CHECK (cohort IN ('treatment', 'control')),
    -- One arm per (user, experiment) — guarantees stability at the DB level: a
    -- second assign attempt hits this and we read the existing row instead.
    CONSTRAINT experiment_assignments_user_experiment_unique
        UNIQUE (user_id, experiment_key)
);

CREATE INDEX IF NOT EXISTS idx_experiment_assignments_user_id
    ON public.experiment_assignments(user_id);
-- Analysis-side: split active-users / D1 / D7 by arm per experiment.
CREATE INDEX IF NOT EXISTS idx_experiment_assignments_experiment_cohort
    ON public.experiment_assignments(experiment_key, cohort);

-- GRANTs (CLAUDE.md migration rule)
GRANT SELECT, INSERT, UPDATE, DELETE ON public.experiment_assignments TO service_role;
-- authenticated: SELECT only (read-own via RLS) — never write its own arm.
GRANT SELECT ON public.experiment_assignments TO authenticated;

-- RLS
ALTER TABLE public.experiment_assignments ENABLE ROW LEVEL SECURITY;

-- authenticated: read ONLY its own row (cannot see other users' arms; no write).
DROP POLICY IF EXISTS experiment_assignments_user_select ON public.experiment_assignments;
CREATE POLICY experiment_assignments_user_select ON public.experiment_assignments
    FOR SELECT TO authenticated
    USING (user_id IN (SELECT id FROM public.users WHERE supabase_user_id = auth.uid()));

-- service_role full access (admin client used by the assignment service)
DROP POLICY IF EXISTS experiment_assignments_service_all ON public.experiment_assignments;
CREATE POLICY experiment_assignments_service_all ON public.experiment_assignments
    FOR ALL TO service_role
    USING (true) WITH CHECK (true);

-- ============================================================================
-- COMMENTS
-- ============================================================================
COMMENT ON TABLE public.experiment_assignments IS
'Deterministic, stable A/B cohort assignment per (user, experiment). First consumer: followup_engine_v0 (treatment=engine, control=legacy one-shot reflect). Stability enforced by the UNIQUE(user_id, experiment_key) + server-side read-before-assign.';
COMMENT ON COLUMN public.experiment_assignments.experiment_key IS
'Experiment identifier, e.g. ''followup_engine_v0''. The table is reusable across experiments.';
COMMENT ON COLUMN public.experiment_assignments.cohort IS
'''treatment'' (gets the feature) or ''control'' (holdout / status quo). Assigned by a stable hash → ~50/50.';

-- ============================================================================
-- VERIFICATION
-- ============================================================================
DO $$
BEGIN
    IF (SELECT count(*) FROM information_schema.tables
        WHERE table_schema = 'public'
          AND table_name = 'experiment_assignments') = 1 THEN
        RAISE NOTICE 'Migration 056 complete: experiment_assignments created';
    END IF;
END$$;

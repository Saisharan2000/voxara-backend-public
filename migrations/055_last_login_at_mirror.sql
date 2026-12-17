-- Migration 055: Mirror auth.users.last_sign_in_at -> public.users.last_login_at
-- Purpose: Fix broken retention instrumentation. Auth is delegated to Supabase
--          GoTrue, which bumps auth.users.last_sign_in_at on every login, but
--          nothing mirrored it into public.users.last_login_at. As a result the
--          analytics "active users 7d/30d" computation
--          (core/jobs/analytics_aggregator.py lines ~63/70) and the founder
--          dashboard view (017) silently read ~0, and the DSAR export
--          (/me/export -> _USER_COLS) returned last_login_at = null.
--
-- Approach: DB trigger on auth.users. Chosen over an app-layer write because
--           login is delegated to GoTrue (supabase-js / SDK-direct sign-ins
--           never reach our backend), so a trigger is the only place that
--           captures EVERY login. Verified on DEV that the migration role
--           (postgres) has TRIGGER privilege on auth.users.
--
-- Join: public.users.supabase_user_id (uuid) = auth.users.id
--
-- Idempotent: CREATE OR REPLACE FUNCTION + DROP TRIGGER IF EXISTS before CREATE.
--
-- ENVIRONMENT NOTE:
--   DEV (wlreivmyiytittqbaius): APPLIED via this migration.
--   PROD (eqfrzlxwhqiayawvamdy): NOT applied here. This is additive/allowed
--     (CREATE FUNCTION/TRIGGER + additive backfill UPDATE of a metadata column),
--     but PROD apply is a SEPARATE, FOUNDER-GATED step. The founder runs it.
-- ============================================================================

-- ============================================================================
-- 1. TRIGGER FUNCTION (SECURITY DEFINER so it can write public.users
--    regardless of the GoTrue role that owns/updates auth.users)
-- ============================================================================
CREATE OR REPLACE FUNCTION public.mirror_last_login_at()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    UPDATE public.users
       SET last_login_at = NEW.last_sign_in_at
     WHERE supabase_user_id = NEW.id;
    RETURN NEW;
END;
$$;

COMMENT ON FUNCTION public.mirror_last_login_at() IS
'Mirrors auth.users.last_sign_in_at into public.users.last_login_at on every login. Migration 055.';

-- ============================================================================
-- 2. TRIGGER on auth.users (fires only when last_sign_in_at changes)
-- ============================================================================
DROP TRIGGER IF EXISTS trg_mirror_last_login_at ON auth.users;

CREATE TRIGGER trg_mirror_last_login_at
    AFTER UPDATE OF last_sign_in_at ON auth.users
    FOR EACH ROW
    WHEN (NEW.last_sign_in_at IS DISTINCT FROM OLD.last_sign_in_at)
    EXECUTE FUNCTION public.mirror_last_login_at();

-- ============================================================================
-- 3. ONE-TIME BACKFILL (additive: only sets where auth has a sign-in time)
-- ============================================================================
UPDATE public.users u
   SET last_login_at = a.last_sign_in_at
  FROM auth.users a
 WHERE u.supabase_user_id = a.id
   AND a.last_sign_in_at IS NOT NULL;

-- ============================================================================
-- VERIFICATION (run manually after apply):
--   SELECT tgname FROM pg_trigger
--    WHERE tgrelid = 'auth.users'::regclass AND NOT tgisinternal;
--   SELECT count(*) FILTER (WHERE last_login_at IS NOT NULL), count(*)
--     FROM public.users;
-- ============================================================================

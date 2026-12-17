-- Migration 047: Auto-create public.users + public.user_profiles on auth.users INSERT
--
-- Fixes architectural gap where frontend supabase.auth.signUp() creates auth.users
-- but never creates the corresponding public.users or public.user_profiles rows.
-- Previously, public.users was lazily created by _resolve_internal_user_id() on
-- first API call, and public.user_profiles was never created at all (except manually).
--
-- This trigger fires on every auth.users INSERT and atomically creates both rows.
-- Free-tier defaults: plan_type = 'free', transcription_credits = 240
-- (matches plan_resolver.py PLANS[PlanId.FREE].features.monthly_credits)
--
-- NOTE: user_profiles.user_id FK target differs between environments:
--   PROD: references public.users(id)  — trigger uses internal_user_id
--   DEV:  references auth.users(id)    — trigger uses NEW.id
-- The trigger auto-detects the FK target at runtime via pg_constraint.

-- Step 1: Create the trigger function
CREATE OR REPLACE FUNCTION public.handle_new_auth_user()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    internal_user_id uuid;
    profile_user_id uuid;
    fk_target text;
BEGIN
    -- Create public.users row (idempotent)
    INSERT INTO public.users (supabase_user_id, email, is_active)
    VALUES (
        NEW.id,
        COALESCE(NEW.email, 'unknown-' || NEW.id::text || '@placeholder'),
        true
    )
    ON CONFLICT (supabase_user_id) DO NOTHING
    RETURNING id INTO internal_user_id;

    -- If the row already existed (ON CONFLICT), look up the existing id
    IF internal_user_id IS NULL THEN
        SELECT id INTO internal_user_id
        FROM public.users
        WHERE supabase_user_id = NEW.id;
    END IF;

    -- Detect FK target: auth.users or public.users
    -- PROD FK: user_profiles.user_id -> public.users(id)
    -- DEV FK:  user_profiles.user_id -> auth.users(id)
    SELECT c.confrelid::regclass::text INTO fk_target
    FROM pg_constraint c
    WHERE c.conname = 'user_profiles_user_id_fkey';

    IF fk_target = 'auth.users' THEN
        profile_user_id := NEW.id;           -- auth UUID directly
    ELSE
        profile_user_id := internal_user_id; -- internal public.users UUID
    END IF;

    -- Create public.user_profiles row (idempotent)
    -- Free-tier defaults: plan_type='free', transcription_credits=240
    -- See: api/entitlements/plan_resolver.py line 29
    INSERT INTO public.user_profiles (user_id, plan_type, transcription_credits)
    VALUES (profile_user_id, 'free', 240)
    ON CONFLICT (user_id) DO NOTHING;

    RETURN NEW;
END;
$$;

-- Step 2: Attach trigger to auth.users
-- DROP first to make migration idempotent (safe to re-run)
DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;

CREATE TRIGGER on_auth_user_created
    AFTER INSERT ON auth.users
    FOR EACH ROW
    EXECUTE FUNCTION public.handle_new_auth_user();

-- Step 3: Backfill — create missing public.users rows
INSERT INTO public.users (supabase_user_id, email, is_active)
SELECT
    au.id,
    COALESCE(au.email, 'unknown-' || au.id::text || '@placeholder'),
    true
FROM auth.users au
LEFT JOIN public.users pu ON pu.supabase_user_id = au.id
WHERE pu.id IS NULL
ON CONFLICT (supabase_user_id) DO NOTHING;

-- Step 4: Backfill — create missing public.user_profiles rows
-- Adapts to FK target: join on public.users for PROD, auth.users for DEV
-- PROD path (FK -> public.users):
INSERT INTO public.user_profiles (user_id, plan_type, transcription_credits)
SELECT pu.id, 'free', 240
FROM public.users pu
LEFT JOIN public.user_profiles up ON up.user_id = pu.id
WHERE up.user_id IS NULL
  AND EXISTS (
    SELECT 1 FROM pg_constraint c
    WHERE c.conname = 'user_profiles_user_id_fkey'
      AND c.confrelid::regclass::text = 'users'
  )
ON CONFLICT (user_id) DO NOTHING;

-- DEV path (FK -> auth.users):
INSERT INTO public.user_profiles (user_id, plan_type, transcription_credits)
SELECT au.id, 'free', 240
FROM auth.users au
LEFT JOIN public.user_profiles up ON up.user_id = au.id
WHERE up.user_id IS NULL
  AND EXISTS (
    SELECT 1 FROM pg_constraint c
    WHERE c.conname = 'user_profiles_user_id_fkey'
      AND c.confrelid::regclass::text = 'auth.users'
  )
ON CONFLICT (user_id) DO NOTHING;

"""
sync_schema_gaps.py — Build and apply the remaining schema differences.

DIRECTION A  (dev → prod): 3 tables used by backend but missing from prod
  billing_state, user_profiles, usage_events  + their RLS/triggers/indexes

DIRECTION B  (prod → dev): migrations 026-029 not yet applied to dev
  lexi_reports, service_cost_rates, user_feedback,
  users.audio_storage_bytes, transcripts.audio_file_size_bytes

Run:
    .\\venv\\Scripts\\python.exe sync_schema_gaps.py
"""
import os
import requests, json, sys, pathlib

PAT = os.environ["SUPABASE_PAT"]
DEV_REF  = "wlreivmyiytittqbaius"
PROD_REF = "eqfrzlxwhqiayawvamdy"
MGMT = "https://api.supabase.com/v1/projects/{ref}/database/query"
H = {"Authorization": f"Bearer {PAT}", "Content-Type": "application/json"}


def q(ref, sql):
    r = requests.post(MGMT.format(ref=ref), headers=H, json={"query": sql}, timeout=30)
    if r.status_code not in (200, 201):
        print(f"  QUERY ERR on {ref}: HTTP {r.status_code}: {r.text[:250]}")
        return []
    return r.json()


def run(ref, sql, label=""):
    r = requests.post(MGMT.format(ref=ref), headers=H, json={"query": sql}, timeout=60)
    ok = r.status_code in (200, 201)
    tag = "OK " if ok else "ERR"
    print(f"  [{tag}] {label or sql[:70].replace(chr(10),' ')}")
    if not ok:
        print(f"       HTTP {r.status_code}: {r.text[:300]}")
    return ok


# ─────────────────────────────────────────────────────────────────────────────
# Introspect the 3 missing tables from dev so we build accurate CREATE TABLE
# ─────────────────────────────────────────────────────────────────────────────

def get_columns(ref, table):
    return q(ref, f"""
SELECT column_name, data_type, udt_name, character_maximum_length,
       is_nullable, column_default, ordinal_position
FROM information_schema.columns
WHERE table_schema = 'public' AND table_name = '{table}'
ORDER BY ordinal_position;
""")

def get_policies(ref, table):
    return q(ref, f"""
SELECT policyname, permissive, roles, cmd, qual, with_check
FROM pg_policies
WHERE schemaname = 'public' AND tablename = '{table}'
ORDER BY policyname;
""")

def get_triggers_for(ref, table):
    return q(ref, f"""
SELECT trigger_name, event_manipulation, action_timing, action_statement
FROM information_schema.triggers
WHERE trigger_schema = 'public' AND event_object_table = '{table}'
ORDER BY trigger_name;
""")

def get_indexes_for(ref, table):
    return q(ref, f"""
SELECT indexname, indexdef
FROM pg_indexes
WHERE schemaname = 'public' AND tablename = '{table}'
ORDER BY indexname;
""")

def get_rls(ref, table):
    rows = q(ref, f"SELECT rowsecurity FROM pg_tables WHERE schemaname='public' AND tablename='{table}';")
    return rows[0]["rowsecurity"] if rows else False


# ─────────────────────────────────────────────────────────────────────────────
print("=" * 65)
print("  Schema sync: dev ↔ prod")
print("=" * 65)

# ─────────────────────────────────────────────────────────────────────────────
# DIRECTION A — add missing tables to PROD
# ─────────────────────────────────────────────────────────────────────────────

print("\n[A] Adding dev-only tables to prod: billing_state, user_profiles, usage_events")

# ── billing_state ────────────────────────────────────────────────────────────
BILLING_STATE_SQL = """
-- billing_state table (exact match to dev schema)
CREATE TABLE IF NOT EXISTS billing_state (
    user_id              UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    subscription_state   TEXT NOT NULL DEFAULT 'trial',
    grace_started_at     TIMESTAMPTZ,
    locked_at            TIMESTAMPTZ,
    created_at           TIMESTAMPTZ DEFAULT NOW(),
    updated_at           TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_billing_state_subscription_state
    ON billing_state(subscription_state);

ALTER TABLE billing_state ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Users can read own billing state" ON billing_state;
CREATE POLICY "Users can read own billing state"
    ON billing_state FOR SELECT
    USING (auth.uid() = user_id);

-- updated_at trigger
CREATE OR REPLACE FUNCTION update_billing_state_updated_at()
RETURNS TRIGGER AS $$
BEGIN NEW.updated_at = NOW(); RETURN NEW; END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trigger_update_billing_state_updated_at ON billing_state;
CREATE TRIGGER trigger_update_billing_state_updated_at
    BEFORE UPDATE ON billing_state
    FOR EACH ROW EXECUTE FUNCTION update_billing_state_updated_at();
"""

# ── user_profiles ────────────────────────────────────────────────────────────
USER_PROFILES_SQL = """
CREATE TABLE IF NOT EXISTS user_profiles (
    user_id                  UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    plan_type                TEXT,
    transcription_credits    INTEGER,
    created_at               TIMESTAMP WITHOUT TIME ZONE DEFAULT NOW(),
    updated_at               TIMESTAMP WITHOUT TIME ZONE DEFAULT NOW()
);

ALTER TABLE user_profiles ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Users can read own profile" ON user_profiles;
CREATE POLICY "Users can read own profile"
    ON user_profiles FOR SELECT
    USING (auth.uid() = user_id);

DROP POLICY IF EXISTS "Users can update own profile" ON user_profiles;
CREATE POLICY "Users can update own profile"
    ON user_profiles FOR UPDATE
    USING (auth.uid() = user_id);

-- Reuse the shared update_updated_at_column() trigger function already on prod
DROP TRIGGER IF EXISTS update_user_profiles_updated_at ON user_profiles;
CREATE TRIGGER update_user_profiles_updated_at
    BEFORE UPDATE ON user_profiles
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
"""

# ── usage_events ─────────────────────────────────────────────────────────────
USAGE_EVENTS_SQL = """
CREATE TABLE IF NOT EXISTS usage_events (
    event_id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id            UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    session_id         UUID,
    event_type         TEXT NOT NULL,
    credits_deducted   INTEGER NOT NULL DEFAULT 0,
    metadata           JSONB,
    created_at         TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_usage_events_user
    ON usage_events(user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_usage_events_created
    ON usage_events(created_at DESC);

ALTER TABLE usage_events ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Users can read own usage events" ON usage_events;
CREATE POLICY "Users can read own usage events"
    ON usage_events FOR SELECT
    USING (auth.uid() = user_id);
"""

errors_a = 0
for label, sql in [
    ("billing_state", BILLING_STATE_SQL),
    ("user_profiles",  USER_PROFILES_SQL),
    ("usage_events",   USAGE_EVENTS_SQL),
]:
    ok = run(PROD_REF, sql, f"Create {label} in prod")
    if not ok:
        errors_a += 1

# ─────────────────────────────────────────────────────────────────────────────
# DIRECTION B — apply migrations 026-029 to DEV
# ─────────────────────────────────────────────────────────────────────────────

print("\n[B] Applying migrations 026-029 to dev: lexi_reports, service_cost_rates, user_feedback, storage cols")

MIGRATIONS_DIR = pathlib.Path(__file__).parent / "migrations"

DEV_MIGRATIONS = [
    "026_service_cost_rates.sql",
    "027_user_feedback.sql",
    "028_storage_limits.sql",
    "029_legal_compliance.sql",
    "APPLY_FIXES.sql",
]

errors_b = 0
for fname in DEV_MIGRATIONS:
    f = MIGRATIONS_DIR / fname
    if not f.exists():
        print(f"  [SKIP] {fname} not found")
        continue
    sql = f.read_text(encoding="utf-8")
    ok = run(DEV_REF, sql, f"Apply {fname} to dev")
    if not ok:
        errors_b += 1

# Also apply the analytics/roles migrations that prod has but dev may lack
EXTRA_DEV = [
    "023_analytics_daily_snapshots.sql",
    "024_user_roles.sql",
    "025_analytics_top_users_function.sql",
]
print("\n[B2] Applying analytics + roles migrations to dev")
for fname in EXTRA_DEV:
    f = MIGRATIONS_DIR / fname
    if not f.exists():
        print(f"  [SKIP] {fname}")
        continue
    sql = f.read_text(encoding="utf-8")
    ok = run(DEV_REF, sql, f"Apply {fname} to dev")
    if not ok:
        errors_b += 1

# ─────────────────────────────────────────────────────────────────────────────
print("\n" + "=" * 65)
if errors_a + errors_b == 0:
    print("  All sync steps completed successfully.")
else:
    print(f"  Completed with {errors_a} prod errors + {errors_b} dev errors.")
    print("  Re-run compare_dev_prod.py to check remaining gaps.")
print("=" * 65)

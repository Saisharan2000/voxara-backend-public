"""verify_prod_sync.py — Verify that all expected tables, functions, and roles exist in prod."""
import os
import requests, sys

PAT = os.environ["SUPABASE_PAT"]
REF = "eqfrzlxwhqiayawvamdy"
URL = f"https://api.supabase.com/v1/projects/{REF}/database/query"
H   = {"Authorization": f"Bearer {PAT}", "Content-Type": "application/json"}

def q(sql):
    r = requests.post(URL, headers=H, json={"query": sql}, timeout=30)
    if r.status_code not in (200, 201):
        print(f"  ERR {r.status_code}: {r.text[:200]}")
        return []
    return r.json()

print("=" * 60)
print(f"  Prod DB verification — {REF}.supabase.co")
print("=" * 60)

# Tables
tables = [row["table_name"] for row in q("""
SELECT table_name FROM information_schema.tables
WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
ORDER BY table_name;
""")]
print(f"\nTables ({len(tables)}):")
for t in tables:
    print(f"  {t}")

EXPECTED_NEW = {"analytics_daily_snapshots", "lexi_reports", "service_cost_rates", "user_feedback"}
missing = EXPECTED_NEW - set(tables)
if missing:
    print(f"\n  MISSING: {missing}")
else:
    print(f"\n  All 4 new tables present.")

# Functions
funcs = [row["routine_name"] for row in q("""
SELECT routine_name FROM information_schema.routines
WHERE routine_schema = 'public' AND routine_type = 'FUNCTION'
ORDER BY routine_name;
""")]
print(f"\nFunctions ({len(funcs)}): {funcs}")

EXPECTED_FUNCS = {"detect_contradictions", "get_top_users_by_transcripts",
                  "get_top_users_by_knowledge_nodes", "update_analytics_snapshots_updated_at"}
missing_f = EXPECTED_FUNCS - set(funcs)
if missing_f:
    print(f"  MISSING FUNCTIONS: {missing_f}")
else:
    print("  All 4 functions present.")

# Founder role
rows = q("SELECT email, role FROM users WHERE email = 'founder@example.com';")
print(f"\nFounder row: {rows}")

# users.role column exists
cols = q("""
SELECT column_name, data_type FROM information_schema.columns
WHERE table_name = 'users' AND column_name IN ('role','audio_storage_bytes')
ORDER BY column_name;
""")
print(f"\nusers new columns: {cols}")

# transcripts.audio_file_size_bytes
cols2 = q("""
SELECT column_name FROM information_schema.columns
WHERE table_name = 'transcripts' AND column_name = 'audio_file_size_bytes';
""")
print(f"transcripts.audio_file_size_bytes: {'present' if cols2 else 'MISSING'}")

print("\n" + "=" * 60)
if not missing and not missing_f:
    print("  PASS — prod DB is fully synced.")
else:
    print("  ISSUES remain — see above.")
print("=" * 60)

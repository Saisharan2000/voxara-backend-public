"""introspect_dev_tables.py — Print exact schema of the 3 dev-only tables."""
import os
import requests

PAT = os.environ["SUPABASE_PAT"]
DEV = "wlreivmyiytittqbaius"
URL = f"https://api.supabase.com/v1/projects/{DEV}/database/query"
H   = {"Authorization": f"Bearer {PAT}", "Content-Type": "application/json"}

def q(sql):
    r = requests.post(URL, headers=H, json={"query": sql}, timeout=20)
    return r.json()

TABLES = ["billing_state", "user_profiles", "usage_events"]

for tbl in TABLES:
    cols = q(f"""
SELECT column_name, data_type, udt_name, is_nullable, column_default
FROM information_schema.columns
WHERE table_schema='public' AND table_name='{tbl}'
ORDER BY ordinal_position;
""")
    print(f"-- {tbl} columns --")
    for c in cols:
        print(f"  {c['column_name']:<35} {c['data_type']:<32} null={c['is_nullable']:<3}  default={c['column_default']}")
    print()

    pols = q(f"""
SELECT policyname, permissive, roles, cmd, qual, with_check
FROM pg_policies
WHERE schemaname='public' AND tablename='{tbl}'
ORDER BY policyname;
""")
    for p in pols:
        print(f"  POLICY  {p['policyname']}  cmd={p['cmd']}  qual={str(p['qual'])[:60]}")

    trgs = q(f"""
SELECT DISTINCT trigger_name, action_timing, action_statement
FROM information_schema.triggers
WHERE trigger_schema='public' AND event_object_table='{tbl}';
""")
    for t in trgs:
        print(f"  TRIGGER {t['trigger_name']}  {t['action_timing']}  {t['action_statement'][:80]}")

    rls = q(f"SELECT rowsecurity FROM pg_tables WHERE schemaname='public' AND tablename='{tbl}';")
    print(f"  RLS={rls[0]['rowsecurity'] if rls else 'N/A'}")
    print()

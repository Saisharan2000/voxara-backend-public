"""
fix_remaining_diffs.py — Fix the 3 actionable gaps after main sync:

1. idx_usage_events_user on DEV: update to composite (user_id, created_at DESC) to match prod
2. lexi_reports + service_cost_rates on DEV: enable RLS to match prod
3. rls_auto_enable function: prod-only utility, intentionally skip
"""
import os
import requests

PAT = os.environ["SUPABASE_PAT"]
DEV_REF  = "wlreivmyiytittqbaius"
PROD_REF = "eqfrzlxwhqiayawvamdy"
MGMT = "https://api.supabase.com/v1/projects/{ref}/database/query"
H = {"Authorization": f"Bearer {PAT}", "Content-Type": "application/json"}


def run(ref, sql, label):
    r = requests.post(MGMT.format(ref=ref), headers=H, json={"query": sql}, timeout=30)
    ok = r.status_code in (200, 201)
    tag = "OK " if ok else "ERR"
    print(f"  [{tag}] {label}")
    if not ok:
        print(f"       HTTP {r.status_code}: {r.text[:300]}")
    return ok


print("=" * 60)
print("  Fixing 3 remaining actionable diffs")
print("=" * 60)

# ── Fix 1: idx_usage_events_user on DEV ─────────────────────────
print("\n[1] Update idx_usage_events_user on DEV to composite index")
run(DEV_REF, """
DROP INDEX IF EXISTS idx_usage_events_user;
CREATE INDEX idx_usage_events_user ON usage_events(user_id, created_at DESC);
""", "Drop + recreate idx_usage_events_user on dev (composite)")

# ── Fix 2: Enable RLS on lexi_reports + service_cost_rates on DEV
print("\n[2] Enable RLS on lexi_reports and service_cost_rates on DEV")
run(DEV_REF, "ALTER TABLE lexi_reports ENABLE ROW LEVEL SECURITY;",
    "Enable RLS on lexi_reports (dev)")
run(DEV_REF, "ALTER TABLE service_cost_rates ENABLE ROW LEVEL SECURITY;",
    "Enable RLS on service_cost_rates (dev)")

# ── Fix 3: rls_auto_enable — intentionally skipped ──────────────
print("\n[3] rls_auto_enable function — prod-only utility, intentionally skipped.")

print("\n" + "=" * 60)
print("  Done. Run compare_dev_prod.py to verify.")
print("=" * 60)

import os
import requests

PAT = os.environ["SUPABASE_PAT"]
H = {"Authorization": f"Bearer {PAT}", "Content-Type": "application/json"}
MGMT = "https://api.supabase.com/v1/projects/{ref}/database/query"

def q(ref, sql):
    r = requests.post(MGMT.format(ref=ref), headers=H, json={"query": sql}, timeout=15)
    return r.json()

# Check index definitions for usage_events.idx_usage_events_user
sql = "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname='public' AND tablename='usage_events' ORDER BY indexname;"
print("DEV usage_events indexes:")
for row in q("wlreivmyiytittqbaius", sql):
    print(f"  {row['indexname']}: {row['indexdef']}")

print("\nPROD usage_events indexes:")
for row in q("eqfrzlxwhqiayawvamdy", sql):
    print(f"  {row['indexname']}: {row['indexdef']}")

# Check RLS status on lexi_reports and service_cost_rates on dev
sql2 = "SELECT tablename, rowsecurity FROM pg_tables WHERE schemaname='public' AND tablename IN ('lexi_reports','service_cost_rates','user_feedback');"
print("\nDEV RLS status:")
for row in q("wlreivmyiytittqbaius", sql2):
    print(f"  {row['tablename']}: rowsecurity={row['rowsecurity']}")

print("\nPROD RLS status:")
for row in q("eqfrzlxwhqiayawvamdy", sql2):
    print(f"  {row['tablename']}: rowsecurity={row['rowsecurity']}")

# Also check what policies exist on prod for lexi_reports, service_cost_rates
sql3 = "SELECT tablename, policyname, cmd, qual FROM pg_policies WHERE schemaname='public' AND tablename IN ('lexi_reports','service_cost_rates') ORDER BY tablename, policyname;"
print("\nPROD policies on lexi_reports/service_cost_rates:")
rows = q("eqfrzlxwhqiayawvamdy", sql3)
if rows:
    for row in rows:
        print(f"  {row['tablename']}.{row['policyname']} ({row['cmd']}): {row.get('qual','')}")
else:
    print("  (none)")

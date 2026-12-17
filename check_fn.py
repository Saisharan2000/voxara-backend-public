import os
import requests

PAT = os.environ["SUPABASE_PAT"]
H = {"Authorization": f"Bearer {PAT}", "Content-Type": "application/json"}
MGMT = "https://api.supabase.com/v1/projects/{ref}/database/query"

SQL = "SELECT routine_name FROM information_schema.routines WHERE routine_schema='public' AND routine_name='update_updated_at_column';"

for ref, name in [("wlreivmyiytittqbaius","dev"), ("eqfrzlxwhqiayawvamdy","prod")]:
    r = requests.post(MGMT.format(ref=ref), headers=H, json={"query": SQL}, timeout=10)
    rows = r.json()
    exists = bool(rows) and any(row.get("routine_name") == "update_updated_at_column" for row in rows)
    print(f"{name}: update_updated_at_column exists = {exists}  (raw: {rows})")

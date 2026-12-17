"""
apply_migration_031.py — Apply migration 031 (webhook_events table) to both Supabase projects

Databases:
  - PROD:  eqfrzlxwhqiayawvamdy.supabase.co
  - DEV:   wlreivmyiytittqbaius.supabase.co

Usage:
    $env:SUPABASE_PAT = "sbp_xxxxxxxxxxxxxxxxxxxx"
    .\\venv\\Scripts\\python.exe apply_migration_031.py
"""

import os, sys, pathlib, json, urllib.request

PAT = os.environ.get("SUPABASE_PAT", "").strip()
if not PAT:
    print("ERROR: SUPABASE_PAT not set.")
    print("  $env:SUPABASE_PAT = 'sbp_...'")
    sys.exit(1)

MIGRATION_SQL = (pathlib.Path(__file__).parent / "migrations" / "031_webhook_events.sql").read_text()

PROJECTS = [
    {"name": "PROD", "ref": "eqfrzlxwhqiayawvamdy"},
    {"name": "DEV",  "ref": "wlreivmyiytittqbaius"},
]

HEADERS = {
    "Authorization": f"Bearer {PAT}",
    "Content-Type":  "application/json",
    "User-Agent":    "python-supabase-mgmt/1.0",
}

success = True
for project in PROJECTS:
    name = project["name"]
    ref  = project["ref"]
    url  = f"https://api.supabase.com/v1/projects/{ref}/database/query"

    print(f"\n{'='*60}")
    print(f"  Applying migration 031 → {name} ({ref})")
    print(f"{'='*60}")

    body = json.dumps({"query": MIGRATION_SQL}).encode()
    req  = urllib.request.Request(url, data=body, headers=HEADERS, method="POST")

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = resp.read().decode()
            print(f"  ✅ {name} — Response: {result}")
    except urllib.error.HTTPError as e:
        body_err = e.read().decode()
        print(f"  ❌ {name} — HTTP {e.code}: {body_err}")
        success = False
    except Exception as e:
        print(f"  ❌ {name} — Exception: {e}")
        success = False

print()
if success:
    print("✅ Migration 031 applied to both PROD and DEV.")
else:
    print("❌ One or more projects failed — check output above.")
    sys.exit(1)

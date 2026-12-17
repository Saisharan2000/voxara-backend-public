"""
apply_ipv6_patch.py — Apply IPv6 anonymization regex fix to prod Supabase DB

Fixes: anonymize_old_ip_addresses() used [0-9a-f:] char class (colon included)
       which caused the /64 capture to greedily span extra groups.
       Result: 2001:db8:85a3:0:0:8a2e:370:: instead of 2001:db8:85a3:0::

--- Option A: Direct Postgres ---
    $env:DATABASE_URL = "postgresql://postgres.eqfrzlxwhqiayawvamdy:PASSWORD@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
    .\\venv\\Scripts\\python.exe apply_ipv6_patch.py

    Get password: Supabase Dashboard > Project > Settings > Database > URI (port 5432)

--- Option B: Personal Access Token ---
    $env:SUPABASE_PAT = "sbp_xxxxxxxxxxxxxxxxxxxx"
    .\\venv\\Scripts\\python.exe apply_ipv6_patch.py

    Get PAT: https://supabase.com/dashboard/account/tokens

--- Option C: Manual (30 seconds) ---
    1. Open: https://supabase.com/dashboard/project/eqfrzlxwhqiayawvamdy/sql/new
    2. Paste contents of:  migrations/patch_020_fix_ipv6_regex.sql
    3. Click Run
"""

import os, sys, pathlib, textwrap, urllib.request, json

PROD_REF = "eqfrzlxwhqiayawvamdy"
PATCH_SQL = pathlib.Path(__file__).parent / "migrations" / "patch_020_fix_ipv6_regex.sql"
MGMT_URL  = f"https://api.supabase.com/v1/projects/{PROD_REF}/database/query"

FALLBACK = textwrap.dedent(f"""
    -----------------------------------------------------------------------
    DATABASE_URL and SUPABASE_PAT are both unset.

    Option A — Set DB password (Supabase > Settings > Database > URI):
        $env:DATABASE_URL = "postgresql://postgres.{PROD_REF}:YOUR_DB_PASSWORD@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
        .\\venv\\Scripts\\python.exe apply_ipv6_patch.py

    Option B — Set PAT (https://supabase.com/dashboard/account/tokens):
        $env:SUPABASE_PAT = "sbp_..."
        .\\venv\\Scripts\\python.exe apply_ipv6_patch.py

    Option C — Paste SQL manually (fastest):
        https://supabase.com/dashboard/project/{PROD_REF}/sql/new
        (File: migrations/patch_020_fix_ipv6_regex.sql)
    -----------------------------------------------------------------------
""")


def apply_via_psycopg2(db_url: str, sql: str) -> bool:
    try:
        import psycopg2
    except ImportError:
        print("  psycopg2 not installed — run: pip install psycopg2-binary")
        return False
    print("  Strategy: psycopg2 direct connection")
    try:
        conn = psycopg2.connect(db_url, connect_timeout=15, sslmode="require")
        conn.autocommit = False
        cur = conn.cursor()
        cur.execute(sql)
        conn.commit()
        cur.close(); conn.close()
        return True
    except Exception as e:
        print(f"  FAILED: {e}")
        try: conn.rollback()
        except: pass
        return False


def apply_via_management_api(pat: str, sql: str) -> bool:
    print("  Strategy: Supabase Management API")
    payload = json.dumps({"query": sql}).encode()
    req = urllib.request.Request(
        MGMT_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {pat}",
            "Content-Type": "application/json",
            "User-Agent": "python-supabase-mgmt/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read())
            print(f"  Response: {body}")
            return True
    except urllib.error.HTTPError as e:
        print(f"  HTTP {e.code}: {e.read().decode()}")
        return False
    except Exception as e:
        print(f"  FAILED: {e}")
        return False


def main():
    if not PATCH_SQL.exists():
        print(f"ERROR: patch file not found: {PATCH_SQL}")
        sys.exit(1)

    sql = PATCH_SQL.read_text(encoding="utf-8")
    db_url = os.getenv("DATABASE_URL")
    pat    = os.getenv("SUPABASE_PAT")

    if not db_url and not pat:
        print(FALLBACK)
        sys.exit(1)

    print(f"\nApplying IPv6 regex patch to prod ({PROD_REF})...")
    ok = False
    if db_url:
        ok = apply_via_psycopg2(db_url, sql)
    elif pat:
        ok = apply_via_management_api(pat, sql)

    if ok:
        print("\n✅  Patch applied — anonymize_old_ip_addresses() now produces correct /64 subnets.")
    else:
        print("\n❌  Patch failed — see error above. Use Option C (manual SQL Editor) as fallback.")
        sys.exit(1)


if __name__ == "__main__":
    main()

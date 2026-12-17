"""
apply_prod_sync.py — Apply PROD_SYNC_023_to_029.sql to prod Supabase DB

TWO ways to run this:

--- Option A: Direct Postgres (needs DB password) ---
    $env:DATABASE_URL = "postgresql://postgres.eqfrzlxwhqiayawvamdy:PASSWORD@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
    .\\venv\\Scripts\\python.exe apply_prod_sync.py

    Where to find DATABASE_URL:
      Supabase Dashboard > Project "voxara prod" > Settings > Database
      > Connection string > Session mode (port 5432 URI)

--- Option B: Supabase Management API (needs Personal Access Token) ---
    $env:SUPABASE_PAT = "sbp_xxxxxxxxxxxxxxxxxxxx"
    .\\venv\\Scripts\\python.exe apply_prod_sync.py

    Where to get a PAT:
      https://supabase.com/dashboard/account/tokens
      Generate new token, give it any name, copy the token.

--- Option C: Paste SQL manually ---
    Open: https://supabase.com/dashboard/project/eqfrzlxwhqiayawvamdy/sql/new
    Open the SQL file, copy all, paste, click Run.
"""

import os
import sys
import pathlib
import re
import textwrap

PROD_REF  = "eqfrzlxwhqiayawvamdy"
SQL_FILE  = pathlib.Path(__file__).parent / "migrations" / "PROD_SYNC_023_to_029.sql"
MGMT_URL  = f"https://api.supabase.com/v1/projects/{PROD_REF}/database/query"

FALLBACK_MSG = textwrap.dedent(f"""
    -----------------------------------------------------------------------
    Neither DATABASE_URL nor SUPABASE_PAT is set.

    Option A -- set DB password (Supabase Dashboard > Settings > Database):
        $env:DATABASE_URL = "postgresql://postgres.{PROD_REF}:PASSWORD@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"

    Option B -- set Personal Access Token (supabase.com/dashboard/account/tokens):
        $env:SUPABASE_PAT = "sbp_xxxxxxxx..."

    Option C -- paste SQL manually:
        https://supabase.com/dashboard/project/{PROD_REF}/sql/new

    SQL file is ready at:
        {SQL_FILE}
    -----------------------------------------------------------------------
""")


# ── Strategy A: direct psycopg2 connection ──────────────────────────────────

def apply_via_psycopg2(db_url: str, sql: str) -> bool:
    try:
        import psycopg2
    except ImportError:
        print("psycopg2 not installed. Run: pip install psycopg2-binary")
        return False

    print("   Strategy: direct Postgres (psycopg2)")
    try:
        conn = psycopg2.connect(db_url, connect_timeout=15, sslmode="require")
        conn.autocommit = False
        cur = conn.cursor()
        cur.execute(sql)
        conn.commit()
        cur.close()
        conn.close()
        return True
    except Exception as exc:
        print(f"   FAILED: {exc}")
        try:
            conn.rollback()
        except Exception:
            pass
        print("   Transaction rolled back -- no partial changes committed.")
        return False


# ── Strategy B: Supabase Management API ─────────────────────────────────────

def _split_statements(sql: str) -> list:
    """
    Split SQL into individual statements, respecting $$-quoted function bodies.
    Semicolons inside $$ ... $$ blocks are NOT treated as statement boundaries.
    """
    statements = []
    current = []
    in_dollar_quote = False

    i = 0
    while i < len(sql):
        ch = sql[i]

        # Detect $$ toggle
        if sql[i:i+2] == "$$":
            in_dollar_quote = not in_dollar_quote
            current.append("$$")
            i += 2
            continue

        # Semicolons outside $$ blocks = statement boundary
        if ch == ";" and not in_dollar_quote:
            current.append(ch)
            stmt = "".join(current).strip()
            non_comment = re.sub(r"--[^\n]*", "", stmt).strip()
            if non_comment:
                statements.append(stmt)
            current = []
            i += 1
            continue

        current.append(ch)
        i += 1

    # Flush any trailing content
    if current:
        stmt = "".join(current).strip()
        non_comment = re.sub(r"--[^\n]*", "", stmt).strip()
        if non_comment:
            statements.append(stmt)

    return statements


def apply_via_management_api(pat: str, sql: str) -> bool:
    try:
        import requests
    except ImportError:
        print("requests not installed. Run: pip install requests")
        return False

    print("   Strategy: Supabase Management API (single-payload)")
    print("   Sending entire SQL file as one query ...")

    headers = {
        "Authorization": f"Bearer {pat}",
        "Content-Type": "application/json",
    }

    # Send the whole file as a single request — the API handles multi-statement
    # SQL including PL/pgSQL dollar-quoted blocks correctly this way.
    resp = requests.post(MGMT_URL, headers=headers, json={"query": sql}, timeout=120)

    if resp.status_code in (200, 201):
        print(f"   HTTP {resp.status_code} OK")
        return True
    else:
        print(f"   HTTP {resp.status_code}: {resp.text[:400]}")
        print()
        print("   Tip: paste the SQL manually in the Dashboard SQL Editor:")
        print(f"   https://supabase.com/dashboard/project/{PROD_REF}/sql/new")
        return False


# ── Main ─────────────────────────────────────────────────────────────────────

def main() -> None:
    if not SQL_FILE.exists():
        print(f"SQL file not found: {SQL_FILE}")
        sys.exit(1)

    sql = SQL_FILE.read_text(encoding="utf-8")

    print("=" * 70)
    print("  PROD DB SYNC -- migrations 019-029")
    print(f"  SQL file : {SQL_FILE.name}")
    print(f"  Target   : {PROD_REF}.supabase.co")
    print("=" * 70)

    db_url = (len(sys.argv) > 1 and sys.argv[1]) or os.getenv("DATABASE_URL")
    pat    = os.getenv("SUPABASE_PAT")

    if db_url:
        ok = apply_via_psycopg2(db_url, sql)
    elif pat:
        ok = apply_via_management_api(pat, sql)
    else:
        print(FALLBACK_MSG)
        sys.exit(0)

    if ok:
        print("\nMigration applied successfully!")
        print("\nVerification query (paste in Supabase SQL Editor):")
        print("  SELECT table_name FROM information_schema.tables")
        print("    WHERE table_schema = 'public' ORDER BY table_name;")
        print("\n  -- Expected new tables: analytics_daily_snapshots, lexi_reports,")
        print("  --                       service_cost_rates, user_feedback")
    else:
        print("\nMigration encountered errors. Check output above.")
        sys.exit(1)


if __name__ == "__main__":
    main()

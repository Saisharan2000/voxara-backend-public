"""
apply_functions_prod.py — Apply PL/pgSQL functions to prod using Management API.
Uses a dollar-quote-aware SQL splitter so $$ bodies are never broken mid-statement.
"""
import os, re, pathlib, sys
import requests

PAT     = os.environ["SUPABASE_PAT"]
REF     = "eqfrzlxwhqiayawvamdy"
URL     = f"https://api.supabase.com/v1/projects/{REF}/database/query"
HEADERS = {"Authorization": f"Bearer {PAT}", "Content-Type": "application/json"}

SQL_FILE = pathlib.Path(__file__).parent / "migrations" / "PROD_SYNC_FUNCTIONS_ONLY.sql"

DQ = "$$"   # dollar-quote delimiter (avoids shell escaping issues)


def split_sql(sql: str) -> list:
    """Split SQL on semicolons, but never inside $$ ... $$ dollar-quoted blocks."""
    stmts = []
    cur   = []
    in_dq = False
    i = 0
    while i < len(sql):
        two = sql[i : i + 2]
        if two == DQ:
            in_dq = not in_dq
            cur.append(DQ)
            i += 2
            continue
        ch = sql[i]
        if ch == ";" and not in_dq:
            cur.append(ch)
            s = "".join(cur).strip()
            nc = re.sub(r"--[^\n]*", "", s).strip()
            if nc:
                stmts.append(s)
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    # flush trailing
    if cur:
        s = "".join(cur).strip()
        if re.sub(r"--[^\n]*", "", s).strip():
            stmts.append(s)
    return stmts


def main():
    sql    = SQL_FILE.read_text(encoding="utf-8")
    stmts  = split_sql(sql)
    errors = []

    print(f"Applying {len(stmts)} statement(s) from {SQL_FILE.name} ...\n")

    for i, stmt in enumerate(stmts, 1):
        preview = stmt.strip()[:70].replace("\n", " ")
        r = requests.post(URL, headers=HEADERS, json={"query": stmt}, timeout=30)
        if r.status_code in (200, 201):
            print(f"  [{i:>2}/{len(stmts)}] OK  {preview}")
        else:
            print(f"  [{i:>2}/{len(stmts)}] ERR {preview}")
            print(f"         HTTP {r.status_code}: {r.text[:300]}")
            errors.append(i)

    print()
    if errors:
        print(f"FAILED statement indices: {errors}")
        sys.exit(1)
    else:
        print("All functions applied successfully!")


if __name__ == "__main__":
    main()

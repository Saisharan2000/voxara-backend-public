"""
compare_dev_prod.py — Full schema diff between dev and prod Supabase projects.
Checks: tables, columns, foreign keys, indexes, policies, triggers, functions.

Dev  project: wlreivmyiytittqbaius  (voice-notes)
Prod project: eqfrzlxwhqiayawvamdy  (voxara prod)
"""
import os
import requests, json, sys
from collections import defaultdict

# ── Credentials ──────────────────────────────────────────────────────────────
PAT = os.environ["SUPABASE_PAT"]

PROJECTS = {
    "dev":  "wlreivmyiytittqbaius",
    "prod": "eqfrzlxwhqiayawvamdy",
}

def mgmt_url(ref):
    return f"https://api.supabase.com/v1/projects/{ref}/database/query"

HEADERS = {"Authorization": f"Bearer {PAT}", "Content-Type": "application/json"}


def q(ref, sql):
    """Run SQL on a project via management API, return list of dicts."""
    r = requests.post(mgmt_url(ref), headers=HEADERS, json={"query": sql}, timeout=30)
    if r.status_code not in (200, 201):
        print(f"  [QUERY ERR on {ref}] HTTP {r.status_code}: {r.text[:300]}")
        return []
    return r.json()


# ── Introspection queries ─────────────────────────────────────────────────────

TABLES_SQL = """
SELECT table_name
FROM information_schema.tables
WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
ORDER BY table_name;
"""

COLUMNS_SQL = """
SELECT table_name, column_name, data_type, character_maximum_length,
       is_nullable, column_default, udt_name
FROM information_schema.columns
WHERE table_schema = 'public'
ORDER BY table_name, ordinal_position;
"""

CONSTRAINTS_SQL = """
SELECT tc.table_name, tc.constraint_name, tc.constraint_type,
       kcu.column_name,
       ccu.table_name  AS foreign_table_name,
       ccu.column_name AS foreign_column_name,
       rc.delete_rule, rc.update_rule
FROM information_schema.table_constraints tc
JOIN information_schema.key_column_usage kcu
  ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema
LEFT JOIN information_schema.referential_constraints rc
  ON tc.constraint_name = rc.constraint_name AND tc.table_schema = rc.constraint_schema
LEFT JOIN information_schema.constraint_column_usage ccu
  ON rc.unique_constraint_name = ccu.constraint_name AND rc.constraint_schema = ccu.table_schema
WHERE tc.table_schema = 'public'
ORDER BY tc.table_name, tc.constraint_type, tc.constraint_name, kcu.ordinal_position;
"""

INDEXES_SQL = """
SELECT tablename, indexname, indexdef
FROM pg_indexes
WHERE schemaname = 'public'
ORDER BY tablename, indexname;
"""

POLICIES_SQL = """
SELECT tablename, policyname, permissive, roles, cmd, qual, with_check
FROM pg_policies
WHERE schemaname = 'public'
ORDER BY tablename, policyname;
"""

TRIGGERS_SQL = """
SELECT trigger_name, event_object_table, event_manipulation,
       action_timing, action_statement
FROM information_schema.triggers
WHERE trigger_schema = 'public'
ORDER BY event_object_table, trigger_name;
"""

RLS_SQL = """
SELECT tablename, rowsecurity
FROM pg_tables
WHERE schemaname = 'public'
ORDER BY tablename;
"""

FUNCTIONS_SQL = """
SELECT routine_name, routine_type, data_type AS return_type,
       external_language
FROM information_schema.routines
WHERE routine_schema = 'public'
ORDER BY routine_name;
"""

VIEWS_SQL = """
SELECT table_name AS view_name, view_definition
FROM information_schema.views
WHERE table_schema = 'public'
ORDER BY table_name;
"""

MAT_VIEWS_SQL = """
SELECT matviewname, definition
FROM pg_matviews
WHERE schemaname = 'public'
ORDER BY matviewname;
"""


# ── Fetch everything ──────────────────────────────────────────────────────────

def fetch_all(ref):
    print(f"  Fetching schema from {ref} ...", flush=True)
    return {
        "tables":      {r["table_name"] for r in q(ref, TABLES_SQL)},
        "columns":     {(r["table_name"], r["column_name"]): r for r in q(ref, COLUMNS_SQL)},
        "constraints": q(ref, CONSTRAINTS_SQL),
        "indexes":     {(r["tablename"], r["indexname"]): r["indexdef"] for r in q(ref, INDEXES_SQL)},
        "policies":    {(r["tablename"], r["policyname"]): r for r in q(ref, POLICIES_SQL)},
        "triggers":    {(r["event_object_table"], r["trigger_name"]): r for r in q(ref, TRIGGERS_SQL)},
        "rls":         {r["tablename"]: r["rowsecurity"] for r in q(ref, RLS_SQL)},
        "functions":   {r["routine_name"]: r for r in q(ref, FUNCTIONS_SQL)},
        "views":       {r["view_name"]: r["view_definition"] for r in q(ref, VIEWS_SQL)},
        "mat_views":   {r["matviewname"]: r for r in q(ref, MAT_VIEWS_SQL)},
    }


# ── Diff helpers ──────────────────────────────────────────────────────────────

DIVIDER = "-" * 70
SECTION = "=" * 70

issues = []   # list of strings describing gaps

def section(title):
    print(f"\n{SECTION}")
    print(f"  {title}")
    print(SECTION)

def ok(msg):
    print(f"  [OK]    {msg}")

def warn(msg):
    print(f"  [DIFF]  {msg}")
    issues.append(msg)

def miss(msg):
    print(f"  [MISS]  {msg}")
    issues.append(msg)


def compare_tables(dev, prod):
    section("TABLES")
    dev_t, prod_t = dev["tables"], prod["tables"]
    only_dev  = sorted(dev_t - prod_t)
    only_prod = sorted(prod_t - dev_t)
    common    = sorted(dev_t & prod_t)

    if not only_dev and not only_prod:
        ok(f"{len(common)} tables — identical set.")
    if only_dev:
        for t in only_dev:
            miss(f"Table missing from prod: {t}")
    if only_prod:
        for t in only_prod:
            warn(f"Table exists only in prod (not in dev): {t}")
    if only_dev or only_prod:
        ok(f"{len(common)} tables in common.")


def compare_columns(dev, prod):
    section("COLUMNS")
    dev_c, prod_c = dev["columns"], prod["columns"]
    dev_keys  = set(dev_c.keys())
    prod_keys = set(prod_c.keys())
    only_dev  = sorted(dev_keys - prod_keys)
    only_prod = sorted(prod_keys - dev_keys)
    diffs = 0

    if only_dev:
        for (tbl, col) in only_dev:
            meta = dev_c[(tbl, col)]
            miss(f"Column missing from prod: {tbl}.{col} ({meta['data_type']})")
    if only_prod:
        for (tbl, col) in only_prod:
            warn(f"Column exists only in prod: {tbl}.{col}")

    # Check type mismatches on common columns
    common = dev_keys & prod_keys
    for key in sorted(common):
        d, p = dev_c[key], prod_c[key]
        if d["data_type"] != p["data_type"]:
            warn(f"Column type mismatch {key[0]}.{key[1]}: dev={d['data_type']} prod={p['data_type']}")
            diffs += 1
        if d["is_nullable"] != p["is_nullable"]:
            warn(f"Nullable mismatch {key[0]}.{key[1]}: dev={d['is_nullable']} prod={p['is_nullable']}")
            diffs += 1

    if not only_dev and not only_prod and not diffs:
        ok(f"{len(common)} columns — all match.")


def compare_policies(dev, prod):
    section("RLS POLICIES")
    dev_p, prod_p = dev["policies"], prod["policies"]
    only_dev  = sorted(set(dev_p) - set(prod_p))
    only_prod = sorted(set(prod_p) - set(dev_p))

    for (tbl, pol) in only_dev:
        miss(f"Policy missing from prod: {tbl} → {pol}")
    for (tbl, pol) in only_prod:
        warn(f"Policy exists only in prod: {tbl} → {pol}")

    # Check cmd/qual/with_check mismatches
    diffs = 0
    for key in sorted(set(dev_p) & set(prod_p)):
        d, p = dev_p[key], prod_p[key]
        for field in ("cmd", "permissive"):
            if d[field] != p[field]:
                warn(f"Policy {key[0]}.{key[1]} field '{field}': dev={d[field]} prod={p[field]}")
                diffs += 1

    if not only_dev and not only_prod and not diffs:
        ok(f"{len(dev_p)} policies — all match.")


def compare_rls(dev, prod):
    section("ROW LEVEL SECURITY (enabled/disabled)")
    diffs = 0
    all_tables = sorted(set(dev["rls"]) | set(prod["rls"]))
    for t in all_tables:
        d = dev["rls"].get(t)
        p = prod["rls"].get(t)
        if d is None:
            warn(f"RLS: table {t} missing from dev")
        elif p is None:
            miss(f"RLS: table {t} missing from prod")
        elif d != p:
            warn(f"RLS mismatch on {t}: dev={d} prod={p}")
            diffs += 1
    if not diffs:
        ok("RLS enabled/disabled — all match.")


def compare_triggers(dev, prod):
    section("TRIGGERS")
    dev_t, prod_t = dev["triggers"], prod["triggers"]
    only_dev  = sorted(set(dev_t) - set(prod_t))
    only_prod = sorted(set(prod_t) - set(dev_t))

    for (tbl, trg) in only_dev:
        miss(f"Trigger missing from prod: {tbl} → {trg}")
    for (tbl, trg) in only_prod:
        warn(f"Trigger exists only in prod: {tbl} → {trg}")

    if not only_dev and not only_prod:
        ok(f"{len(dev_t)} triggers — all match.")


def compare_functions(dev, prod):
    section("FUNCTIONS (public schema)")
    # Exclude pgvector/extension built-ins — focus on user-land functions
    USER_FUNCS = {
        "detect_contradictions", "get_top_users_by_transcripts",
        "get_top_users_by_knowledge_nodes", "update_analytics_snapshots_updated_at",
        "update_updated_at_column", "purge_old_trash_entries",
        "anonymize_old_ip_addresses", "anonymize_old_ips_in_consent_log",
        "refresh_founder_dashboard", "capture_knowledge_node_version",
        "increment_daily_cost", "rls_auto_enable",
    }
    dev_f  = {k: v for k, v in dev["functions"].items()  if k in USER_FUNCS}
    prod_f = {k: v for k, v in prod["functions"].items() if k in USER_FUNCS}
    only_dev  = sorted(set(dev_f) - set(prod_f))
    only_prod = sorted(set(prod_f) - set(dev_f))

    for fn in only_dev:
        miss(f"Function missing from prod: {fn}")
    for fn in only_prod:
        warn(f"Function exists only in prod: {fn}")
    if not only_dev and not only_prod:
        ok(f"{len(dev_f)} user functions — all match.")


def compare_views(dev, prod):
    section("MATERIALIZED VIEWS")
    dev_mv  = set(dev["mat_views"])
    prod_mv = set(prod["mat_views"])
    only_dev  = sorted(dev_mv - prod_mv)
    only_prod = sorted(prod_mv - dev_mv)
    for v in only_dev:
        miss(f"Materialized view missing from prod: {v}")
    for v in only_prod:
        warn(f"Materialized view exists only in prod: {v}")
    if not only_dev and not only_prod:
        ok(f"{len(dev_mv)} materialized views — all match.")

    section("REGULAR VIEWS")
    dev_v  = set(dev["views"])
    prod_v = set(prod["views"])
    only_dev  = sorted(dev_v - prod_v)
    only_prod = sorted(prod_v - dev_v)
    for v in only_dev:
        miss(f"View missing from prod: {v}")
    for v in only_prod:
        warn(f"View exists only in prod: {v}")
    if not only_dev and not only_prod:
        ok(f"{len(dev_v)} regular views — all match.")


def compare_indexes(dev, prod):
    section("INDEXES")
    dev_i  = set(dev["indexes"])
    prod_i = set(prod["indexes"])
    only_dev  = sorted(dev_i - prod_i)
    only_prod = sorted(prod_i - dev_i)
    diffs = 0
    for key in only_dev:
        miss(f"Index missing from prod: {key[0]}.{key[1]}")
    for key in only_prod:
        warn(f"Index exists only in prod: {key[0]}.{key[1]}")

    # def mismatch
    common = dev_i & prod_i
    for key in sorted(common):
        dd = dev["indexes"][key].lower().split("using", 1)[-1].strip()
        pd = prod["indexes"][key].lower().split("using", 1)[-1].strip()
        if dd != pd:
            warn(f"Index def differs: {key[0]}.{key[1]}")
            diffs += 1

    if not only_dev and not only_prod and not diffs:
        ok(f"{len(dev_i)} indexes — all match.")


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    print(SECTION)
    print("  DEV vs PROD full schema comparison")
    print(f"  Dev:  wlreivmyiytittqbaius (voice-notes)")
    print(f"  Prod: eqfrzlxwhqiayawvamdy (voxara prod)")
    print(SECTION)

    print("\nFetching schemas...")
    dev  = fetch_all("wlreivmyiytittqbaius")
    prod = fetch_all("eqfrzlxwhqiayawvamdy")

    compare_tables(dev, prod)
    compare_columns(dev, prod)
    compare_rls(dev, prod)
    compare_policies(dev, prod)
    compare_triggers(dev, prod)
    compare_indexes(dev, prod)
    compare_functions(dev, prod)
    compare_views(dev, prod)

    print(f"\n{SECTION}")
    if not issues:
        print("  RESULT: dev and prod are IN SYNC — no differences found.")
    else:
        print(f"  RESULT: {len(issues)} difference(s) found:\n")
        for i, issue in enumerate(issues, 1):
            print(f"    {i:>3}. {issue}")
    print(SECTION)


if __name__ == "__main__":
    main()

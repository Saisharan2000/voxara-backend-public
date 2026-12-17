"""
fix_founder_auth_metadata.py — Set raw_app_meta_data.role = "founder" for
founder@example.com in prod Supabase auth.users.

This makes the JWT issued to the founder include { role: "founder" } in
app_metadata, matching what dev already has.

Run:
    cd voice-notes-ai/backend_v2
    .\\venv\\Scripts\\python.exe fix_founder_auth_metadata.py
"""

import os
import sys
from dotenv import load_dotenv
from supabase import create_client

# ── Prod credentials (override via env if preferred) ────────────────────────
load_dotenv()

PROD_URL = os.environ["PROD_SUPABASE_URL"]
PROD_KEY = os.environ["PROD_SUPABASE_KEY"]

FOUNDER_EMAIL = "founder@example.com"


def main() -> None:
    print("=" * 65)
    print("  Fix founder auth.users app_metadata → role: founder")
    print("  Project: eqfrzlxwhqiayawvamdy  (voxara prod)")
    print("=" * 65)

    db = create_client(PROD_URL, PROD_KEY)

    # ── Step 1: Look up supabase_user_id from public.users ──────────────────
    print(f"\n1. Looking up {FOUNDER_EMAIL} in public.users …")
    row = db.table("users").select("id, email, role, supabase_user_id").eq("email", FOUNDER_EMAIL).execute()

    if not row.data:
        print(f"   ❌  {FOUNDER_EMAIL} not found in public.users.  Run PROD_SYNC first.")
        sys.exit(1)

    user_row = row.data[0]
    print(f"   ✅  Found: id={user_row['id']}  role={user_row.get('role', 'user')}")

    # supabase_user_id is the FK into auth.users
    auth_uid = user_row.get("supabase_user_id") or user_row["id"]
    print(f"   auth.users UID: {auth_uid}")

    # ── Step 2: Check current auth metadata ─────────────────────────────────
    print(f"\n2. Fetching current auth.users record …")
    try:
        auth_user = db.auth.admin.get_user_by_id(auth_uid)
        current_meta = getattr(auth_user.user, "app_metadata", {}) or {}
        print(f"   Current app_metadata: {current_meta}")

        if current_meta.get("role") == "founder":
            print("   ✅  app_metadata.role is already 'founder' — nothing to do.")
            _verify(db)
            return
    except Exception as exc:
        print(f"   ⚠️  Could not read auth user: {exc}")
        print("   Proceeding with update anyway …")

    # ── Step 3: Set app_metadata.role = "founder" ───────────────────────────
    print(f"\n3. Updating auth.users app_metadata …")
    try:
        result = db.auth.admin.update_user_by_id(
            auth_uid,
            {"app_metadata": {"role": "founder"}}
        )
        updated_meta = getattr(result.user, "app_metadata", {}) or {}
        print(f"   ✅  Updated app_metadata: {updated_meta}")
    except Exception as exc:
        print(f"   ❌  Update failed: {exc}")
        sys.exit(1)

    # ── Step 4: Verify ───────────────────────────────────────────────────────
    _verify(db)


def _verify(db) -> None:
    """Re-fetch and print final state."""
    print("\n4. Final verification …")
    row = db.table("users").select("email, role").eq("email", FOUNDER_EMAIL).execute()
    if row.data:
        r = row.data[0]
        print(f"   public.users   → email={r['email']}  role={r.get('role', 'user')}")

    try:
        # Re-read auth user to show app_metadata
        pub_uid = row.data[0]["id"] if row.data else None
        if pub_uid:
            sub_row = db.table("users").select("supabase_user_id").eq("email", FOUNDER_EMAIL).execute()
            auth_uid2 = (sub_row.data[0].get("supabase_user_id") or pub_uid) if sub_row.data else pub_uid
            auth_user2 = db.auth.admin.get_user_by_id(auth_uid2)
            meta2 = getattr(auth_user2.user, "app_metadata", {}) or {}
            print(f"   auth.users     → app_metadata={meta2}")
    except Exception as exc:
        print(f"   (Could not re-fetch auth user: {exc})")

    print("\n✅  Done — founder auth metadata is set.")
    print("   The next JWT issued to this user will include app_metadata.role = 'founder'.")


if __name__ == "__main__":
    main()

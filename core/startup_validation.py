"""
Voxara Backend — Environment Startup Validation
================================================
Validates that all required environment variables are present
and well-formed before the application starts.

Called from main.py before uvicorn.run().
Raises SystemExit with a clear human-readable message on failure so
misconfigurations are caught immediately at deploy time — not at runtime
when a user's request fails.
"""

import os
import sys
from pathlib import Path


# ---------------------------------------------------------------------------
# Variable definitions
# ---------------------------------------------------------------------------

# Required in ALL environments
_ALWAYS_REQUIRED: list[tuple[str, str]] = [
    ("SUPABASE_URL",              "Supabase project URL (https://xxx.supabase.co)"),
    ("SUPABASE_ANON_KEY",         "Supabase anon/public key"),
    ("SUPABASE_SERVICE_ROLE_KEY", "Supabase service role key"),
]

# Required in staging/production (not enforced in development for easier local setup)
_PROD_REQUIRED: list[tuple[str, str]] = [
    ("DEEPGRAM_API_KEY",           "Deepgram API key for transcription"),
    ("AWS_ACCESS_KEY_ID",          "AWS access key (S3 audio storage)"),
    ("AWS_SECRET_ACCESS_KEY",      "AWS secret key"),
    ("AWS_REGION",                 "AWS region (e.g. ap-south-1)"),
]

# Required only in production
# Note: STRIPE_SECRET_KEY / STRIPE_WEBHOOK_SECRET removed — Phase 12.0 (billing via RevenueCat)
_PRODUCTION_ONLY: list[tuple[str, str]] = [
    ("APPLE_SHARED_SECRET",            "Apple IAP shared secret"),
    ("REVENUECAT_WEBHOOK_SECRET",      "RevenueCat webhook authorization secret (Track 12.X)"),
]

VALID_ENVIRONMENTS = {"development", "staging", "production"}


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

def validate_env() -> None:
    """
    Validate environment variables on startup.
    Raises SystemExit(1) with a clear error message if any check fails.
    Call this before starting uvicorn.
    """
    errors: list[str] = []
    environment = os.getenv("ENVIRONMENT", "development").lower()

    # 1. ENVIRONMENT value
    if environment not in VALID_ENVIRONMENTS:
        errors.append(
            f"ENVIRONMENT='{environment}' is invalid. "
            f"Must be one of: {', '.join(sorted(VALID_ENVIRONMENTS))}"
        )
        # Can't continue sensibly without a valid environment
        _fail(errors)

    # 2. Always-required vars
    for var, description in _ALWAYS_REQUIRED:
        _check_present(var, description, errors)

    # 3. Production/staging required vars
    if environment in ("staging", "production"):
        for var, description in _PROD_REQUIRED:
            _check_present(var, description, errors)

    # 4. Production-only vars
    if environment == "production":
        for var, description in _PRODUCTION_ONLY:
            _check_present(var, description, errors)

    # 5. Google credentials file path (if set, file must exist)
    gac = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    if gac:
        if not Path(gac).is_file():
            errors.append(
                f"GOOGLE_APPLICATION_CREDENTIALS='{gac}' is set but the file does not exist.\n"
                f"  Expected path: {gac}\n"
                f"  Run infra/secrets-setup.sh to install the credentials file."
            )

    # 6. DEBUG should be False in production
    if environment == "production":
        debug_val = os.getenv("DEBUG", "false").lower()
        if debug_val == "true":
            errors.append(
                "DEBUG=true is not allowed in production. Set DEBUG=false in .env.production."
            )

    # 7. SERVER_RELOAD should be False in production
    if environment == "production":
        reload_val = os.getenv("SERVER_RELOAD", "true").lower()
        if reload_val == "true":
            errors.append(
                "SERVER_RELOAD=true is not allowed in production. "
                "Set SERVER_RELOAD=false in .env.production."
            )

    if errors:
        _fail(errors)

    # All good — print a quick summary
    supabase_host = os.getenv("SUPABASE_URL", "").split("//")[-1].split(".")[0][:12]
    llm = os.getenv("LLM_PROVIDER", "mock")
    print(f"[startup] Environment  : {environment}")
    print(f"[startup] Supabase     : {supabase_host}... ✓")
    print(f"[startup] LLM provider : {llm}")
    print(f"[startup] Validation   : OK — all required env vars present")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _check_present(var: str, description: str, errors: list[str]) -> None:
    value = os.getenv(var, "").strip()
    if not value or value.startswith("CHANGE_ME"):
        errors.append(f"Missing or placeholder: {var}  ({description})")


def _fail(errors: list[str]) -> None:
    print("\n" + "=" * 70, file=sys.stderr)
    print("  Voxara Backend — STARTUP CONFIGURATION ERROR", file=sys.stderr)
    print("=" * 70, file=sys.stderr)
    print(f"\n  {len(errors)} error(s) found:\n", file=sys.stderr)
    for i, err in enumerate(errors, 1):
        for j, line in enumerate(err.splitlines()):
            prefix = f"  {i}. " if j == 0 else "     "
            print(f"{prefix}{line}", file=sys.stderr)
    print("\n  Fix the above errors in your .env file before starting.", file=sys.stderr)
    print("  Templates:  backend_v2/infra/.env.production.template", file=sys.stderr)
    print("              backend_v2/infra/.env.staging.template", file=sys.stderr)
    print("=" * 70 + "\n", file=sys.stderr)
    sys.exit(1)

#!/usr/bin/env bash
# =============================================================================
# Voxara — Secrets Directory & Google Credentials Setup
#
# Creates /opt/voxara/secrets/ with correct permissions and moves
# google-credentials.json to a secure location off the code tree.
#
# Usage:
#   # From the project root on the EC2 server:
#   chmod +x infra/secrets-setup.sh
#   sudo ./infra/secrets-setup.sh /path/to/google-credentials.json
#
# After running, update GOOGLE_APPLICATION_CREDENTIALS in .env.production:
#   GOOGLE_APPLICATION_CREDENTIALS=/opt/voxara/secrets/google-credentials.json
# =============================================================================

set -euo pipefail

GOOGLE_CREDS_SRC="${1:-}"
SECRETS_DIR="/opt/voxara/secrets"
APP_USER="ubuntu"  # change if your EC2 user is different

echo "======================================================"
echo "  Voxara — Secrets Directory Setup"
echo "======================================================"

if [[ $EUID -ne 0 ]]; then
  echo "ERROR: Run as root (sudo)." >&2
  exit 1
fi

# ── Create secrets directory ───────────────────────────────────────────────────
echo "Creating $SECRETS_DIR ..."
mkdir -p "$SECRETS_DIR"
chown "$APP_USER:$APP_USER" "$SECRETS_DIR"
chmod 700 "$SECRETS_DIR"
echo "  Directory: $SECRETS_DIR (chmod 700) ✓"

# ── Move Google credentials ────────────────────────────────────────────────────
if [[ -n "$GOOGLE_CREDS_SRC" ]]; then
  if [[ ! -f "$GOOGLE_CREDS_SRC" ]]; then
    echo "ERROR: Source file not found: $GOOGLE_CREDS_SRC" >&2
    exit 1
  fi

  DEST="$SECRETS_DIR/google-credentials.json"
  cp "$GOOGLE_CREDS_SRC" "$DEST"
  chown "$APP_USER:$APP_USER" "$DEST"
  chmod 400 "$DEST"
  echo "  Google credentials: $DEST (chmod 400) ✓"
  echo ""
  echo "Set in .env.production:"
  echo "  GOOGLE_APPLICATION_CREDENTIALS=$DEST"
else
  echo "  Skipping Google credentials (no source file provided)"
  echo "  To install later:"
  echo "    sudo cp /path/to/google-credentials.json $SECRETS_DIR/"
  echo "    sudo chmod 400 $SECRETS_DIR/google-credentials.json"
fi

# ── Verify no secrets in code tree ────────────────────────────────────────────
echo ""
echo "Checking for committed secrets in git history..."
CREDS_IN_GIT=$(git -C /opt/voxara log --all --full-history --name-only 2>/dev/null \
  | grep -i "google-credentials\|google_credentials" || true)
if [[ -n "$CREDS_IN_GIT" ]]; then
  echo "WARNING: google-credentials.json appears in git history!"
  echo "Run: git filter-branch or BFG Repo-Cleaner to purge it."
else
  echo "  git history: no google-credentials.json detected ✓"
fi

echo ""
echo "======================================================"
echo "  Secrets Setup Complete"
echo "======================================================"
echo ""
echo "Secrets directory: $SECRETS_DIR"
ls -la "$SECRETS_DIR" 2>/dev/null || true

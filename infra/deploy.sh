#!/usr/bin/env bash
# =============================================================================
# Voxara — Backend Deployment Script
#
# Idempotent: safe to run multiple times (re-deploy = latest git + restart).
#
# Usage (from the EC2 server):
#   cd /opt/voxara
#   git pull origin main
#   sudo ./backend_v2/infra/deploy.sh
#
# Or for a full fresh deploy on a new server:
#   sudo ./backend_v2/infra/deploy.sh --bootstrap
#
# Flags:
#   --bootstrap   First-time setup: installs system deps, nginx, creates venv,
#                 installs service file, creates log dirs.
#   (none)        Normal deploy: pull, pip install, restart service.
# =============================================================================

set -euo pipefail

APP_DIR="/opt/voxara"
BACKEND_DIR="$APP_DIR/backend_v2"
VENV_DIR="$BACKEND_DIR/venv"
LOG_DIR="/var/log/voxara"
SERVICE_NAME="voxara"
NGINX_CONF="$BACKEND_DIR/infra/nginx.conf"
SERVICE_FILE="$BACKEND_DIR/infra/voxara.service"
BOOTSTRAP=false

for arg in "$@"; do
  case $arg in
    --bootstrap) BOOTSTRAP=true ;;
  esac
done

echo "======================================================"
echo "  Voxara — Backend Deploy $(date '+%Y-%m-%d %H:%M:%S')"
echo "  Mode: $([ "$BOOTSTRAP" = true ] && echo 'BOOTSTRAP' || echo 'UPDATE')"
echo "======================================================"

# --- Preflight ---
if [[ $EUID -ne 0 ]]; then
  echo "ERROR: Run as root (sudo)." >&2
  exit 1
fi

if [[ ! -d "$BACKEND_DIR" ]]; then
  echo "ERROR: $BACKEND_DIR not found. Clone the repo to $APP_DIR first." >&2
  exit 1
fi

# ============================================================================
# BOOTSTRAP: First-time server setup
# ============================================================================
if [[ "$BOOTSTRAP" = true ]]; then
  echo ""
  echo "── Bootstrap: System packages ──────────────────────────────────────"
  apt-get update -q
  apt-get install -y \
    python3.11 python3.11-venv python3-pip \
    nginx \
    git curl build-essential libpq-dev \
    ffmpeg \
    snapd

  echo ""
  echo "── Bootstrap: Log directory ─────────────────────────────────────────"
  mkdir -p "$LOG_DIR"
  chown ubuntu:ubuntu "$LOG_DIR"
  chmod 755 "$LOG_DIR"
  echo "  Created: $LOG_DIR ✓"

  echo ""
  echo "── Bootstrap: Python venv ───────────────────────────────────────────"
  if [[ ! -d "$VENV_DIR" ]]; then
    python3.11 -m venv "$VENV_DIR"
    chown -R ubuntu:ubuntu "$VENV_DIR"
    echo "  venv created: $VENV_DIR ✓"
  else
    echo "  venv already exists ✓"
  fi

  echo ""
  echo "── Bootstrap: Nginx site config ─────────────────────────────────────"
  if [[ -f "$NGINX_CONF" ]]; then
    cp "$NGINX_CONF" /etc/nginx/sites-available/voxara
    ln -sf /etc/nginx/sites-available/voxara /etc/nginx/sites-enabled/voxara
    rm -f /etc/nginx/sites-enabled/default  # remove nginx default page
    
    # Add rate limit zones to nginx.conf http block (idempotent)
    if ! grep -q "api_limit" /etc/nginx/nginx.conf; then
      sed -i '/http {/a \    limit_req_zone $binary_remote_addr zone=api_limit:10m rate=10r/s;\n    limit_req_zone $binary_remote_addr zone=login_limit:10m rate=5r/m;' \
        /etc/nginx/nginx.conf
    fi
    
    nginx -t && systemctl enable nginx && systemctl reload nginx
    echo "  Nginx configured ✓"
  else
    echo "  WARNING: $NGINX_CONF not found — nginx not configured"
  fi

  echo ""
  echo "── Bootstrap: Systemd service ───────────────────────────────────────"
  if [[ -f "$SERVICE_FILE" ]]; then
    cp "$SERVICE_FILE" /etc/systemd/system/voxara.service
    systemctl daemon-reload
    systemctl enable voxara
    echo "  Service installed and enabled ✓"
  else
    echo "  WARNING: $SERVICE_FILE not found — service not installed"
  fi

  echo ""
  echo "── Bootstrap: Verify .env.production ───────────────────────────────"
  if [[ ! -f "$BACKEND_DIR/.env.production" ]]; then
    echo "  WARNING: .env.production not found!"
    echo "  Copy and fill in: $BACKEND_DIR/infra/.env.production.template"
    echo "    cp $BACKEND_DIR/infra/.env.production.template $BACKEND_DIR/.env.production"
    echo "    vim $BACKEND_DIR/.env.production"
    echo "    chmod 400 $BACKEND_DIR/.env.production"
  else
    echo "  .env.production exists ✓ (chmod 400)"
    chmod 400 "$BACKEND_DIR/.env.production"
  fi
fi

# ============================================================================
# ALWAYS: Pull latest code + install deps + restart
# ============================================================================

echo ""
echo "── Python dependencies ──────────────────────────────────────────────"
sudo -u ubuntu "$VENV_DIR/bin/pip" install --quiet --upgrade pip
sudo -u ubuntu "$VENV_DIR/bin/pip" install --quiet -r "$BACKEND_DIR/requirements.txt"
echo "  Dependencies installed ✓"

echo ""
echo "── Restarting backend service ───────────────────────────────────────"
systemctl restart "$SERVICE_NAME"

# Give uvicorn 5 seconds to start
sleep 5

if systemctl is-active --quiet "$SERVICE_NAME"; then
  echo "  $SERVICE_NAME: RUNNING ✓"
else
  echo "  ERROR: $SERVICE_NAME failed to start!" >&2
  journalctl -u "$SERVICE_NAME" -n 30 --no-pager >&2
  exit 1
fi

echo ""
echo "── Health check ─────────────────────────────────────────────────────"
HEALTH=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8000/health 2>/dev/null || echo "000")
if [[ "$HEALTH" == "200" ]]; then
  echo "  /health → HTTP $HEALTH ✓"
else
  echo "  WARNING: /health returned HTTP $HEALTH (backend may still be starting)"
fi

echo ""
echo "======================================================"
echo "  Deploy Complete — $(date '+%Y-%m-%d %H:%M:%S')"
echo "======================================================"
echo ""
echo "Useful commands:"
echo "  systemctl status voxara"
echo "  journalctl -u voxara -f"
echo "  tail -f $LOG_DIR/backend.log"
echo "  tail -f $LOG_DIR/backend-error.log"
echo "  curl https://api.voxara.in/health"

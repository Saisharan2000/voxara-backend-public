#!/usr/bin/env bash
# =============================================================================
# Voxara — Quick Redeploy Script (existing server only)
#
# Pulls latest backend_v2, rebuilds Docker image, restarts container,
# and surgically injects the /lexi/ Nginx block if it's missing.
# Certbot SSL config is NOT touched.
#
# Usage (run on EC2 as ubuntu, NOT root):
#   cd /opt/voxara/backend_v2
#   bash infra/redeploy.sh
# =============================================================================

set -euo pipefail

BACKEND_DIR="/opt/voxara/backend_v2"
NGINX_SITE="/etc/nginx/sites-available/voxara"

echo "======================================================"
echo "  Voxara — Redeploy  $(date '+%Y-%m-%d %H:%M:%S')"
echo "======================================================"

# ── 1. Pull latest code ────────────────────────────────────────────────────
echo ""
echo "── Pulling latest backend_v2 ────────────────────────────────────────"
cd "$BACKEND_DIR"
git pull origin master
echo "  git pull ✓"

# ── 2. Rebuild + restart Docker container ─────────────────────────────────
echo ""
echo "── Rebuilding Docker image ──────────────────────────────────────────"
docker compose build --no-cache
echo "  Build ✓"

echo ""
echo "── Restarting container ─────────────────────────────────────────────"
docker compose down
docker compose up -d
echo "  Container started ✓"

# ── 3. Health check ────────────────────────────────────────────────────────
echo ""
echo "── Health check (waiting 10s for uvicorn to start) ──────────────────"
sleep 10
HEALTH=$(curl -sf -o /dev/null -w "%{http_code}" http://127.0.0.1:8000/health 2>/dev/null || echo "000")
if [[ "$HEALTH" == "200" ]]; then
  echo "  /health → HTTP $HEALTH ✓"
else
  echo "  ERROR: /health returned HTTP $HEALTH — check container logs:" >&2
  docker compose logs --tail=40 >&2
  exit 1
fi

# ── 4. Nginx: inject /lexi/ block if missing ──────────────────────────────
echo ""
echo "── Nginx: checking /lexi/ location block ────────────────────────────"

if sudo grep -q "location /lexi/" "$NGINX_SITE" 2>/dev/null; then
  echo "  /lexi/ block already present — updating timeouts to 90s..."
  sudo sed -i 's/proxy_send_timeout    35s;/proxy_send_timeout    90s;/' "$NGINX_SITE"
  sudo sed -i 's/proxy_read_timeout    35s;/proxy_read_timeout    90s;/' "$NGINX_SITE"
  echo "  Timeouts updated ✓"
else
  echo "  Injecting /lexi/ block into $NGINX_SITE ..."

  LEXI_BLOCK='
    # --- Lexi chat: Groq LLM can take 25s + DB queries + network overhead ---
    location /lexi/ {
        proxy_pass         http://127.0.0.1:8000;
        proxy_http_version 1.1;

        proxy_set_header   Host              \$host;
        proxy_set_header   X-Real-IP         \$remote_addr;
        proxy_set_header   X-Forwarded-For   \$proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto \$scheme;

        proxy_connect_timeout 10s;
        proxy_send_timeout    90s;
        proxy_read_timeout    90s;
    }'

  # Insert before the last closing brace of the HTTPS server block
  sudo sed -i "s|# --- Root / API docs ---|${LEXI_BLOCK}\n\n    # --- Root / API docs ---|" "$NGINX_SITE"

  # Verify the injection worked
  if sudo grep -q "location /lexi/" "$NGINX_SITE"; then
    echo "  Injected ✓"
  else
    echo "  WARNING: sed injection may have failed — add /lexi/ block manually" >&2
  fi
fi

echo ""
echo "── Reloading Nginx ──────────────────────────────────────────────────"
sudo nginx -t && sudo systemctl reload nginx
echo "  Nginx reload ✓"

# ── 5. Final check via HTTPS ───────────────────────────────────────────────
echo ""
echo "── HTTPS health check ───────────────────────────────────────────────"
HTTPS_HEALTH=$(curl -sf -o /dev/null -w "%{http_code}" https://api.voxara.store/health 2>/dev/null || echo "000")
if [[ "$HTTPS_HEALTH" == "200" ]]; then
  echo "  https://api.voxara.store/health → HTTP $HTTPS_HEALTH ✓"
else
  echo "  WARNING: HTTPS health returned $HTTPS_HEALTH (SSL/DNS may need a moment)"
fi

echo ""
echo "======================================================"
echo "  Redeploy Complete — $(date '+%Y-%m-%d %H:%M:%S')"
echo "======================================================"
echo ""
echo "Useful commands:"
echo "  docker compose logs -f           # live backend logs"
echo "  docker compose ps                # container status"
echo "  sudo nginx -t                    # test nginx config"
echo "  curl https://api.voxara.store/health"
echo "  curl https://api.voxara.store/terms   # verify legal pages"
echo "  curl https://api.voxara.store/privacy"

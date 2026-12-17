#!/usr/bin/env bash
# =============================================================================
# Voxara — Certbot SSL Certificate Setup
# Domain: api.voxara.in
#
# Run once on the EC2 server after nginx is installed and the nginx.conf
# site config is in place with HTTP responding on port 80.
#
# Usage:
#   chmod +x infra/certbot-setup.sh
#   sudo ./infra/certbot-setup.sh api.voxara.in admin@voxara.in
#
# What this does:
#   1. Installs snapd (if not present) and Certbot via snap
#   2. Obtains a Let's Encrypt certificate for the domain
#   3. Configures nginx automatically (--nginx plugin)
#   4. Verifies auto-renewal with a dry run
#   5. Adds renewal cron job (Certbot auto-installs this — we verify it)
#
# Let's Encrypt is FREE. Certificates are valid for 90 days and
# auto-renew every 60 days via the certbot cron job.
# =============================================================================

set -euo pipefail

DOMAIN="${1:-api.voxara.in}"
EMAIL="${2:-admin@voxara.in}"

echo "======================================================"
echo "  Voxara — Let's Encrypt SSL Certificate Setup"
echo "  Domain : $DOMAIN"
echo "  Email  : $EMAIL"
echo "======================================================"

# --- Preflight checks ---
if [[ $EUID -ne 0 ]]; then
  echo "ERROR: This script must be run as root (use sudo)." >&2
  exit 1
fi

if ! nginx -v &>/dev/null; then
  echo "ERROR: nginx is not installed. Install nginx first:" >&2
  echo "  sudo apt-get update && sudo apt-get install -y nginx" >&2
  exit 1
fi

# Verify port 80 is reachable (DNS must already point to this server)
echo "Checking that $DOMAIN resolves to this server..."
SERVER_IP=$(curl -s https://api.ipify.org)
DNS_IP=$(dig +short "$DOMAIN" | tail -1)
if [[ "$DNS_IP" != "$SERVER_IP" ]]; then
  echo "WARNING: $DOMAIN resolves to $DNS_IP but this server's IP is $SERVER_IP"
  echo "DNS must point to this server before Certbot can issue a certificate."
  echo "Please update your DNS A record and re-run this script."
  exit 1
fi
echo "DNS OK: $DOMAIN → $SERVER_IP"

# --- Install Certbot via snap ---
echo ""
echo "Installing Certbot..."
apt-get update -q
apt-get install -y snapd
snap install core
snap refresh core
snap install --classic certbot
ln -sf /snap/bin/certbot /usr/bin/certbot

# --- Create webroot for ACME challenge ---
mkdir -p /var/www/certbot

# --- Obtain certificate ---
echo ""
echo "Obtaining SSL certificate for $DOMAIN..."
certbot --nginx \
  --non-interactive \
  --agree-tos \
  --email "$EMAIL" \
  --domains "$DOMAIN" \
  --redirect

# --- Verify auto-renewal ---
echo ""
echo "Testing auto-renewal (dry run)..."
certbot renew --dry-run
echo "Auto-renewal dry run: OK"

# --- Verify cron job ---
echo ""
echo "Verifying renewal cron job..."
if [ -f /etc/cron.d/certbot ]; then
  echo "Certbot cron found: /etc/cron.d/certbot"
  cat /etc/cron.d/certbot
elif systemctl is-active --quiet snap.certbot.renew.timer 2>/dev/null; then
  echo "Certbot renewal timer active (systemd timer)"
  systemctl status snap.certbot.renew.timer
else
  # Add manual cron if neither exists
  echo "Adding manual renewal cron job (runs twice daily)..."
  echo "0 */12 * * * root certbot renew --quiet --nginx" > /etc/cron.d/certbot
  chmod 644 /etc/cron.d/certbot
  echo "Cron job installed: /etc/cron.d/certbot"
fi

# --- Reload nginx ---
echo ""
echo "Reloading nginx..."
nginx -t && systemctl reload nginx

# --- Final verification ---
echo ""
echo "======================================================"
echo "  SSL Certificate Setup Complete!"
echo "======================================================"
echo ""
echo "Verification commands:"
echo "  curl -I https://$DOMAIN/health"
echo "  openssl s_client -connect $DOMAIN:443 -servername $DOMAIN < /dev/null"
echo "  certbot certificates"
echo ""
echo "Certificate details:"
certbot certificates 2>/dev/null || true

echo ""
echo "HTTPS is now active. The mobile app should use:"
echo "  API_BASE_URL=https://$DOMAIN"
echo "  WS_BASE_URL=wss://$DOMAIN"

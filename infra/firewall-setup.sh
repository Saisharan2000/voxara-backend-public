#!/usr/bin/env bash
# =============================================================================
# Voxara — Firewall Setup (UFW + EC2 Security Group documentation)
#
# Run once on the server after EC2 instance is provisioned.
# Updates the local UFW rules. EC2 security group rules must be
# configured separately via the AWS Console (see infra/AWS_SECURITY_GROUP.md).
#
# Usage:
#   chmod +x infra/firewall-setup.sh
#   sudo ./infra/firewall-setup.sh <YOUR_SSH_SOURCE_IP>
#
# Example:
#   sudo ./infra/firewall-setup.sh 203.0.113.45    # restrict SSH to your IP
#   sudo ./infra/firewall-setup.sh any              # allow SSH from anywhere (not recommended)
# =============================================================================

set -euo pipefail

SSH_SOURCE="${1:-}"

echo "======================================================"
echo "  Voxara — UFW Firewall Configuration"
echo "======================================================"

if [[ $EUID -ne 0 ]]; then
  echo "ERROR: Run as root (sudo)." >&2
  exit 1
fi

if [[ -z "$SSH_SOURCE" ]]; then
  echo "Usage: sudo $0 <YOUR_IP_OR_CIDR>"
  echo "Example: sudo $0 203.0.113.45"
  echo ""
  echo "To find your current IP: curl -s https://api.ipify.org"
  exit 1
fi

# Install UFW if not present
if ! command -v ufw &>/dev/null; then
  apt-get update -q && apt-get install -y ufw
fi

# Reset to a clean state
echo ""
echo "Resetting UFW rules..."
ufw --force reset

# ── Default policies ──────────────────────────────────────────────────────────
ufw default deny incoming
ufw default allow outgoing
echo "Defaults: deny incoming / allow outgoing"

# ── SSH (restricted to specified source) ──────────────────────────────────────
if [[ "$SSH_SOURCE" == "any" ]]; then
  echo "WARNING: Allowing SSH from any IP — restrict this in production!"
  ufw allow 22/tcp comment "SSH (unrestricted — update to specific IP)"
else
  ufw allow from "$SSH_SOURCE" to any port 22 proto tcp comment "SSH from dev IP"
  echo "SSH allowed from: $SSH_SOURCE"
fi

# ── HTTP / HTTPS ───────────────────────────────────────────────────────────────
ufw allow 80/tcp  comment "HTTP (redirects to HTTPS)"
ufw allow 443/tcp comment "HTTPS (Voxara API)"

# ── Enable UFW ─────────────────────────────────────────────────────────────────
echo ""
echo "Enabling UFW..."
ufw --force enable

# ── Status report ─────────────────────────────────────────────────────────────
echo ""
echo "======================================================"
echo "  UFW Firewall Configuration Complete"
echo "======================================================"
ufw status verbose
echo ""
echo "NEXT STEP: Configure EC2 Security Group in AWS Console."
echo "See: infra/AWS_SECURITY_GROUP.md"

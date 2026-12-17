# Voxara — Secrets Rotation Procedures

This document defines rotation schedules and step-by-step instructions
for all secrets used by the Voxara backend in production.

---

## Rotation Schedule

| Secret | Variable | Rotation Interval | Next Due | Method |
|---|---|---|---|---|
| Deepgram API Key | `DEEPGRAM_API_KEY` | Every 90 days | — | Deepgram Dashboard |
| Groq API Key | `GROQ_API_KEY` | Every 90 days | — | Groq Console |
| OpenAI API Key | `OPENAI_API_KEY` | Every 90 days | — | OpenAI Platform |
| Anthropic API Key | `ANTHROPIC_API_KEY` | Every 90 days | — | Anthropic Console |
| AWS Access Keys | `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | Every 90 days | — | AWS IAM Console |
| Supabase Service Role Key | `SUPABASE_SERVICE_ROLE_KEY` | Every 180 days | — | Supabase Project Settings |
| Stripe Secret Key | `STRIPE_SECRET_KEY` | On compromise only | — | Stripe Dashboard |
| Apple Shared Secret | `APPLE_SHARED_SECRET` | On compromise only | — | App Store Connect |
| Google Cloud SA Key | `GOOGLE_APPLICATION_CREDENTIALS` (file) | Every 180 days | — | GCP Console |

---

## Zero-Downtime Rotation Procedure

The systemd service automatically restarts on config change.
Follow this pattern for all secret rotations:

```bash
# 1. Generate new key in the service's dashboard/console
# 2. SSH into the server
ssh ubuntu@api.voxara.in

# 3. Edit the env file (do NOT use nano on a prod server — use vim or tee)
sudo vim /opt/voxara/backend_v2/.env.production
# Update the relevant variable value

# 4. Restart the backend (systemd will pick up new env)
sudo systemctl restart voxara

# 5. Verify the service is running
sudo systemctl status voxara
curl -s https://api.voxara.in/health

# 6. Revoke the OLD key in the provider's dashboard
# (only after confirming new key works)
```

---

## Per-Provider Instructions

### Deepgram
1. Go to [console.deepgram.com](https://console.deepgram.com) → API Keys
2. Create new key (name it `voxara-prod-YYYY-MM`)
3. Copy new key → update `DEEPGRAM_API_KEY` in `.env.production`
4. Restart service → verify health
5. Delete old key in Deepgram console

### Groq
1. Go to [console.groq.com](https://console.groq.com) → API Keys
2. Create new key → copy
3. Update `GROQ_API_KEY` → restart → verify
4. Delete old key

### AWS Access Keys (IAM)
1. Go to AWS Console → IAM → Users → `voxara-backend` user
2. Create new access key (limit: 2 active keys)
3. Update `AWS_ACCESS_KEY_ID` + `AWS_SECRET_ACCESS_KEY` → restart → verify
4. Deactivate old key (set to Inactive) → after 24 hours, delete it
5. **Never delete immediately** — deactivate first to confirm no issues

### Supabase Service Role Key
1. Go to Supabase Project → Project Settings → API
2. Click "Reset service role secret" (this invalidates the old key immediately)
3. **Warning:** Update `.env.production` and restart the backend BEFORE clicking reset
   — or users will experience downtime between reset and service restart
4. Recommended: Use maintenance window or off-peak hours

### Google Cloud Service Account Key
1. Go to GCP Console → IAM & Admin → Service Accounts
2. Select the Voxara service account → Manage Keys → Add Key → JSON
3. Download the new key file
4. Run `sudo infra/secrets-setup.sh /path/to/new-key.json` on the server
5. Restart service → verify
6. Delete old key from GCP Console

### Stripe Secret Key
Stripe keys should only be rotated on suspected compromise (rotation invalidates
all existing webhook signatures and requires updating `.env.production`).
1. Stripe Dashboard → Developers → API Keys → Roll API key
2. Update `STRIPE_SECRET_KEY` + `STRIPE_WEBHOOK_SECRET` → restart
3. Update Stripe webhook endpoint to use new secret

---

## Emergency: Key Compromise

If any key is suspected compromised:

1. **Revoke the key immediately** in the provider's dashboard
2. SSH into server and update `.env.production` with new key
3. `sudo systemctl restart voxara`
4. Check logs: `sudo journalctl -u voxara -n 100`
5. Review access logs for suspicious activity
6. Rotate all related keys as a precaution

---

## Audit Trail

Update this table each time a rotation is performed:

| Date | Secret Rotated | Rotated By | Notes |
|---|---|---|---|
| — | — | — | Initial setup |

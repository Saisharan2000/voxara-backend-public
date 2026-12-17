# Voxara — EC2 Security Group Configuration

## Security Group Name: `voxara-backend-sg`

Configure this in **AWS Console → EC2 → Security Groups**.

---

## Inbound Rules

| Type | Protocol | Port | Source | Description |
|---|---|---|---|---|
| SSH | TCP | 22 | `<YOUR_DEV_IP>/32` | Developer SSH access only — **never use 0.0.0.0/0** |
| HTTP | TCP | 80 | `0.0.0.0/0, ::/0` | Public HTTP (nginx redirects to HTTPS) |
| Custom TCP | TCP | 443 | `0.0.0.0/0, ::/0` | Public HTTPS (Voxara API) |

## Outbound Rules

| Type | Protocol | Port | Destination | Description |
|---|---|---|---|---|
| All traffic | All | All | `0.0.0.0/0` | Allow all outbound (Supabase, Deepgram, AWS S3, etc.) |

---

## Step-by-Step Setup

### Step 1: Launch EC2 Instance

1. AWS Console → EC2 → Launch Instance
2. **Name:** `voxara-backend-prod`
3. **AMI:** Ubuntu Server 22.04 LTS (64-bit x86) — `ami-0f58b397bc5c1f2e8` (ap-south-1)
4. **Instance type:** `t3.small` (2 vCPU, 2 GB RAM — sufficient for India pilot)
5. **Key pair:** Create new → `voxara-backend-key` → Download `.pem` file (KEEP SAFE)
6. **Network:** Default VPC, subnet in `ap-south-1a`
7. **Security group:** Create new → `voxara-backend-sg`

### Step 2: Configure Security Group (during launch)

Under "Network settings → Edit":

| Rule | Type | Port | Source |
|---|---|---|---|
| 1 | SSH | 22 | My IP (auto-fills your current IP) |
| 2 | HTTP | 80 | Anywhere (IPv4 + IPv6) |
| 3 | HTTPS | 443 | Anywhere (IPv4 + IPv6) |

### Step 3: Allocate Elastic IP

After instance launches:
1. EC2 → Elastic IPs → Allocate Elastic IP address → Allocate
2. Actions → Associate Elastic IP → select `voxara-backend-prod`
3. **Copy the Elastic IP** — this is your static server IP

### Step 4: Update DNS

In your domain registrar (e.g., Route 53 or Namecheap):
- Add A record: `api.voxara.in` → `<ELASTIC_IP>` — TTL: 300s
- Wait for DNS propagation: `dig +short api.voxara.in` should return `<ELASTIC_IP>`

### Step 5: SSH into Server

```bash
# Set correct permissions on key file
chmod 400 ~/voxara-backend-key.pem

# SSH in
ssh -i ~/voxara-backend-key.pem ubuntu@<ELASTIC_IP>
```

---

## Updating SSH Source IP (when your dev IP changes)

```bash
# Find your current IP
curl -s https://api.ipify.org

# In AWS Console:
# EC2 → Security Groups → voxara-backend-sg → Inbound rules → Edit inbound rules
# Update SSH rule Source from old IP to new IP/32
```

---

## Instance Sizing Guide (scale up as traffic grows)

| Phase | Instance | vCPU | RAM | Monthly Cost (ap-south-1) |
|---|---|---|---|---|
| India pilot | `t3.small` | 2 | 2 GB | ~$17/month |
| Growth | `t3.medium` | 2 | 4 GB | ~$34/month |
| Scale | `t3.large` | 2 | 8 GB | ~$67/month |
| Multi-region | Add US/EU instances with same setup | — | — | — |

Storage: Start with 20 GB gp3 SSD — increase as audio files grow.

"""
Health check router — Track 27 Phase 27.1 + 27.5.

Endpoints:
  GET /health          — basic liveness probe (existing)
  GET /health/infra    — deep infrastructure health check (new)
"""

import os
import shutil
import ssl
import socket
import time
from datetime import datetime
from typing import Any

import boto3
from fastapi import APIRouter
from api.schemas.response import HealthResponse

router = APIRouter()

# Module-level start time for uptime tracking
_start_time = time.time()


@router.api_route("/health", methods=["GET", "HEAD"], response_model=HealthResponse)
def health():
    """
    Basic liveness probe — used by Nginx + CloudWatch health check.

    Returns:
        Status indicating API is operational.
    """
    return HealthResponse(status="ok")


def _check_ssl_expiry(hostname: str = "api.voxara.store") -> dict:
    """Check SSL certificate expiry for the given hostname."""
    try:
        ctx = ssl.create_default_context()
        with ctx.wrap_socket(socket.socket(), server_hostname=hostname) as s:
            s.settimeout(5)
            s.connect((hostname, 443))
            cert = s.getpeercert()
            expiry_str = cert["notAfter"]
            expiry = datetime.strptime(expiry_str, "%b %d %H:%M:%S %Y %Z")
            days_left = (expiry - datetime.utcnow()).days
            return {
                "expires_in_days": days_left,
                "status": "ok" if days_left > 14 else "warning",
            }
    except Exception as e:
        return {"expires_in_days": -1, "status": f"error: {type(e).__name__}"}


@router.get("/health/infra")
def health_infra() -> dict[str, Any]:
    """
    Deep infrastructure health check.

    Called every 5 min by CloudWatch; surfaced in FounderDashboardScreen.
    Intentionally unauthenticated — returns no secrets or internal IPs.
    """
    results: dict[str, Any] = {}

    # 1. Supabase connectivity
    try:
        from infra.supabase.client import get_supabase_client
        sb = get_supabase_client()
        sb.table("users").select("id").limit(1).execute()
        results["supabase"] = "ok"
    except Exception as e:
        results["supabase"] = f"error: {type(e).__name__}"

    # 2. S3 connectivity
    try:
        bucket = os.getenv("S3_BUCKET_NAME", "")
        s3 = boto3.client(
            "s3",
            region_name=os.getenv("AWS_REGION", "ap-south-1"),
        )
        s3.head_bucket(Bucket=bucket)
        results["s3"] = "ok"
    except Exception as e:
        results["s3"] = f"error: {type(e).__name__}"

    # 3. Disk space
    usage = shutil.disk_usage("/")
    disk_free_gb = round(usage.free / (1024 ** 3), 1)
    disk_used_pct = round((usage.used / usage.total) * 100, 1)
    results["disk_free_gb"] = disk_free_gb
    results["disk_used_pct"] = disk_used_pct
    results["disk"] = "warning" if disk_used_pct > 80 else "ok"

    # 4. SSL certificate check
    results["ssl"] = _check_ssl_expiry("api.voxara.store")

    # 5. Uptime
    results["uptime_seconds"] = int(time.time() - _start_time)

    # Overall status
    degraded = any(
        isinstance(results.get(k), str) and ("error" in results[k] or results[k] == "warning")
        for k in ("supabase", "s3", "disk")
    ) or results["ssl"].get("status") not in ("ok",)
    results["status"] = "degraded" if degraded else "ok"

    return results

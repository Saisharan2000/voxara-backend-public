"""
Track 27 Phase 27.1 — tests for /health and /health/infra endpoints.

Gate criteria:
  R27.1.1  GET /health → {"status": "ok"}
  R27.1.2  GET /health/infra → all required keys present
  R27.1.3  /health/infra requires no auth (no Authorization header needed)
  R27.1.4  S3 error does not crash the endpoint — returns "s3": "error: ..."
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

# Ensure project root is on path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from api.app import create_app  # noqa: E402

_app = create_app()
_client = TestClient(_app)

INFRA_REQUIRED_KEYS = {
    "status",
    "supabase",
    "s3",
    "disk",
    "disk_free_gb",
    "disk_used_pct",
    "ssl",
    "uptime_seconds",
}

# Common patch helpers — always applied in infra tests
_SSL_PATCH = {"expires_in_days": 87, "status": "ok"}


def _sb_mock():
    """Return a mock supabase client chain that succeeds silently."""
    m = MagicMock()
    m.return_value.table.return_value.select.return_value.limit.return_value.execute.return_value = MagicMock()
    return m


def _s3_ok_mock():
    """Return a boto3 module mock whose client.head_bucket succeeds."""
    m = MagicMock()
    m.client.return_value.head_bucket.return_value = {}
    return m


# ---------------------------------------------------------------------------
# R27.1.1  Basic liveness probe
# ---------------------------------------------------------------------------

def test_health_basic():
    """GET /health returns {"status": "ok"} with no auth required."""
    resp = _client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


# ---------------------------------------------------------------------------
# R27.1.2 + R27.1.3  Infra endpoint returns all required keys, no auth
# ---------------------------------------------------------------------------

def test_health_infra_structure():
    """
    GET /health/infra returns all required keys and is accessible without a
    Bearer token (R27.1.3).
    """
    sb_fn = _sb_mock()
    with patch("api.routers.health._check_ssl_expiry", return_value=_SSL_PATCH), \
         patch("api.routers.health.boto3", _s3_ok_mock()), \
         patch("infra.supabase.client.get_supabase_client", new=sb_fn):
        resp = _client.get("/health/infra")

    assert resp.status_code == 200
    data = resp.json()
    missing = INFRA_REQUIRED_KEYS - data.keys()
    assert not missing, f"Missing keys in /health/infra response: {missing}"
    assert data["status"] in ("ok", "degraded")
    assert isinstance(data["uptime_seconds"], int)
    assert isinstance(data["disk_used_pct"], float)


# ---------------------------------------------------------------------------
# R27.1.4  S3 error does not crash the endpoint
# ---------------------------------------------------------------------------

def test_health_infra_s3_error_does_not_crash():
    """
    When boto3.client.head_bucket raises, /health/infra still returns 200
    with s3 containing an error string (not a 500).
    """
    boto3_error_mock = MagicMock()
    boto3_error_mock.client.return_value.head_bucket.side_effect = RuntimeError("NoSuchBucket")

    sb_fn = _sb_mock()
    with patch("api.routers.health._check_ssl_expiry", return_value=_SSL_PATCH), \
         patch("api.routers.health.boto3", boto3_error_mock), \
         patch("infra.supabase.client.get_supabase_client", new=sb_fn):
        resp = _client.get("/health/infra")

    assert resp.status_code == 200
    data = resp.json()
    assert "error" in data["s3"].lower(), f"Expected error in s3 field, got: {data['s3']}"
    assert data["status"] == "degraded"

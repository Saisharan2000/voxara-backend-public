"""
Tests for POST /webhooks/revenuecat — Track 12.X Phase A gate.

Gate:
    python -m pytest tests/ -k "revenuecat" --tb=short -v

Expected:
    test_revenuecat_invalid_signature  → 403
    test_revenuecat_initial_purchase   → 200  {"status": "ok"}
    test_revenuecat_duplicate_event    → 200  {"status": "already_processed"}
"""

import hashlib
import hmac
import json
import os
from datetime import datetime, timezone
from uuid import UUID
from unittest.mock import MagicMock, patch


# postgrest.exceptions is mocked by conftest.py (sys.modules guard),
# so we cannot import the real APIError at module level.  Define a
# lightweight stand-in for the FK-violation test and patch it into
# the production module at test time.
class _RealAPIError(Exception):
    """Stand-in for postgrest.exceptions.APIError in mocked test env."""
    def __init__(self, data: dict):
        self.code = str(data.get("code", ""))
        self.message = data.get("message", "")
        super().__init__(self.message)

# Set the webhook secret in the process environment before any app import.
# The endpoint reads it at request time via os.getenv(), so it must be present
# in os.environ when the test runs.
_TEST_SECRET = "test-webhook-secret-abc123"
os.environ.setdefault("REVENUECAT_WEBHOOK_SECRET", _TEST_SECRET)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _sig(body_bytes: bytes, secret: str = _TEST_SECRET) -> str:
    """Compute the HMAC-SHA256 hex digest that the endpoint expects."""
    return hmac.new(secret.encode(), body_bytes, hashlib.sha256).hexdigest()


def _body(event_type: str = "INITIAL_PURCHASE", event_id: str = "evt_001") -> bytes:
    """Build a minimal RevenueCat webhook payload."""
    return json.dumps({
        "event": {
            "type": event_type,
            "id": event_id,
            "app_user_id": "550e8400-e29b-41d4-a716-446655440000",
            "product_id": "com.voxara.professional",
        }
    }).encode()


def _make_empty_supabase() -> MagicMock:
    """Supabase mock where the idempotency SELECT returns no rows (new event)."""
    mock = MagicMock()
    mock.table.return_value.select.return_value.eq.return_value.execute.return_value.data = []
    return mock


def _make_duplicate_supabase() -> MagicMock:
    """Supabase mock where the idempotency SELECT returns a row (duplicate event)."""
    mock = MagicMock()
    mock.table.return_value.select.return_value.eq.return_value.execute.return_value.data = [
        {"id": 1}
    ]
    return mock


# ---------------------------------------------------------------------------
# Test 1 — Invalid HMAC signature → 403
# ---------------------------------------------------------------------------

def test_revenuecat_invalid_signature():
    from fastapi.testclient import TestClient
    from api.app import app

    body = _body()

    with patch("api.routes.webhooks.get_supabase_admin", return_value=_make_empty_supabase()):
        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/webhooks/revenuecat",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-RevenueCat-Signature": "completely-wrong-signature",
            },
        )

    assert response.status_code == 403


# ---------------------------------------------------------------------------
# Test 2 — Valid signature + INITIAL_PURCHASE → 200 {"status": "ok"}
# ---------------------------------------------------------------------------

def test_revenuecat_initial_purchase():
    from fastapi.testclient import TestClient
    from api.app import app

    body = _body("INITIAL_PURCHASE", "evt_purchase_001")
    sig = _sig(body)
    mock_db = _make_empty_supabase()

    with patch("api.routes.webhooks.get_supabase_admin", return_value=mock_db):
        client = TestClient(app, raise_server_exceptions=True)
        response = client.post(
            "/webhooks/revenuecat",
            content=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {_TEST_SECRET}",
            },
        )

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    # Supabase should have been called (plan activation update + idempotency insert)
    assert mock_db.table.called


# ---------------------------------------------------------------------------
# Test 3 — Duplicate event_id → 200 {"status": "already_processed"} (idempotent)
# ---------------------------------------------------------------------------

def test_revenuecat_duplicate_event():
    from fastapi.testclient import TestClient
    from api.app import app

    body = _body("INITIAL_PURCHASE", "evt_duplicate_001")
    mock_db = _make_duplicate_supabase()

    with patch("api.routes.webhooks.get_supabase_admin", return_value=mock_db):
        client = TestClient(app, raise_server_exceptions=True)
        response = client.post(
            "/webhooks/revenuecat",
            content=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {_TEST_SECRET}",
            },
        )

    assert response.status_code == 200
    assert response.json() == {"status": "already_processed"}
    # No insert should be called — short-circuited by idempotency check
    mock_db.table.return_value.insert.assert_not_called()


# ---------------------------------------------------------------------------
# Track 43 Phase 4: POST /billing/confirm-purchase
# ---------------------------------------------------------------------------

_TEST_USER_ID = "550e8400-e29b-41d4-a716-446655440000"


def _make_auth_user():
    from auth.models import AuthUser
    return AuthUser(
        user_id=_TEST_USER_ID,
        email="test@voxara.app",
        email_confirmed_at=None,
        created_at=datetime.now(timezone.utc),
    )


def _make_confirm_supabase():
    """Supabase mock for confirm-purchase: users lookup returns internal ID."""
    mock = MagicMock()

    def _table(name):
        t = MagicMock()
        # SELECT chain — _resolve_internal_user_id needs .maybe_single().execute()
        select_chain = MagicMock()
        single_result = MagicMock()
        single_result.data = {"id": _TEST_USER_ID}
        select_chain.eq.return_value = select_chain
        select_chain.maybe_single.return_value.execute.return_value = single_result
        t.select.return_value = select_chain
        # UPDATE chain
        t.update.return_value.eq.return_value.execute.return_value = MagicMock(data=[{}])
        # UPSERT chain
        t.upsert.return_value.execute.return_value = MagicMock(data=[{}])
        return t

    mock.table = _table
    return mock


def test_confirm_purchase_success():
    from fastapi.testclient import TestClient
    from api.app import app
    from auth.middleware import get_current_user

    mock_db = _make_confirm_supabase()
    app.dependency_overrides[get_current_user] = _make_auth_user

    with patch("api.routes.webhooks.get_supabase_admin", return_value=mock_db), \
         patch("api.routes.webhooks._resolve_internal_user_id", return_value=UUID(_TEST_USER_ID)):
        client = TestClient(app, raise_server_exceptions=True)
        response = client.post("/billing/confirm-purchase", json={
            "product_id": "com.voxara.student_monthly",
        })

    app.dependency_overrides.clear()
    assert response.status_code == 200
    data = response.json()
    assert data["plan_id"] == "student_pro"
    assert data["credits"] == 2745
    assert "activated" in data["message"].lower()


def test_confirm_purchase_unknown_product_defaults_professional():
    from fastapi.testclient import TestClient
    from api.app import app
    from auth.middleware import get_current_user

    mock_db = _make_confirm_supabase()
    app.dependency_overrides[get_current_user] = _make_auth_user

    with patch("api.routes.webhooks.get_supabase_admin", return_value=mock_db), \
         patch("api.routes.webhooks._resolve_internal_user_id", return_value=UUID(_TEST_USER_ID)):
        client = TestClient(app, raise_server_exceptions=True)
        response = client.post("/billing/confirm-purchase", json={
            "product_id": "com.voxara.unknown_product",
        })

    app.dependency_overrides.clear()
    assert response.status_code == 200
    data = response.json()
    assert data["plan_id"] == "professional_pro"


def test_confirm_purchase_unauthenticated():
    from fastapi.testclient import TestClient
    from api.app import app
    from auth.middleware import get_current_user

    app.dependency_overrides[get_current_user] = lambda: None

    client = TestClient(app, raise_server_exceptions=False)
    response = client.post("/billing/confirm-purchase", json={
        "product_id": "com.voxara.student_monthly",
    })

    app.dependency_overrides.clear()
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# Track 44: Subscription lifecycle webhook tests
# ---------------------------------------------------------------------------

def _auth_headers() -> dict:
    """Headers with correct Bearer authorization for the webhook endpoint."""
    return {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {_TEST_SECRET}",
    }


def _body_ext(event_type: str, event_id: str = "evt_044",
              product_id: str = "com.voxara.professional",
              expiration_at_ms: int | None = None,
              new_product_id: str | None = None) -> bytes:
    """Build a RevenueCat webhook payload with optional Track 44 fields."""
    event = {
        "type": event_type,
        "id": event_id,
        "app_user_id": _TEST_USER_ID,
        "product_id": product_id,
    }
    if expiration_at_ms is not None:
        event["expiration_at_ms"] = expiration_at_ms
    if new_product_id is not None:
        event["new_product_id"] = new_product_id
    return json.dumps({"event": event}).encode()


def test_cancellation_sets_cancel_at_period_end():
    """CANCELLATION should set cancel_at_period_end=True, NOT downgrade to free."""
    from fastapi.testclient import TestClient
    from api.app import app

    body = _body_ext("CANCELLATION", "evt_cancel_001", expiration_at_ms=1800000000000)
    mock_db = _make_empty_supabase()

    with patch("api.routes.webhooks.get_supabase_admin", return_value=mock_db):
        client = TestClient(app, raise_server_exceptions=True)
        response = client.post("/webhooks/revenuecat", content=body, headers=_auth_headers())

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    # Verify the update call used cancel_at_period_end=True (not subscription_state=canceled)
    update_calls = mock_db.table.return_value.update.call_args_list
    assert len(update_calls) >= 1
    payload = update_calls[0][0][0]
    assert payload["cancel_at_period_end"] is True
    # Should NOT have set plan_id to free
    assert "plan_id" not in payload


def test_expiration_downgrades_to_free():
    """EXPIRATION should downgrade to free and clear cancel flags."""
    from fastapi.testclient import TestClient
    from api.app import app

    body = _body_ext("EXPIRATION", "evt_expire_001")
    mock_db = _make_empty_supabase()

    with patch("api.routes.webhooks.get_supabase_admin", return_value=mock_db):
        client = TestClient(app, raise_server_exceptions=True)
        response = client.post("/webhooks/revenuecat", content=body, headers=_auth_headers())

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    update_calls = mock_db.table.return_value.update.call_args_list
    assert len(update_calls) >= 1
    payload = update_calls[0][0][0]
    assert payload["subscription_state"] == "free"
    assert payload["plan_id"] == "free"
    assert payload["cancel_at_period_end"] is False


def test_product_change_activates_new_plan():
    """PRODUCT_CHANGE should activate the new plan and clear cancel flags."""
    from fastapi.testclient import TestClient
    from api.app import app

    body = _body_ext(
        "PRODUCT_CHANGE", "evt_change_001",
        product_id="com.voxara.student",
        new_product_id="com.voxara.power_monthly",
    )
    mock_db = _make_empty_supabase()

    with patch("api.routes.webhooks.get_supabase_admin", return_value=mock_db):
        client = TestClient(app, raise_server_exceptions=True)
        response = client.post("/webhooks/revenuecat", content=body, headers=_auth_headers())

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    update_calls = mock_db.table.return_value.update.call_args_list
    assert len(update_calls) >= 1
    payload = update_calls[0][0][0]
    assert payload["subscription_state"] == "active"
    assert payload["plan_id"] == "power"
    assert payload["cancel_at_period_end"] is False


def test_uncancellation_clears_cancel_flag():
    """UNCANCELLATION should clear cancel_at_period_end."""
    from fastapi.testclient import TestClient
    from api.app import app

    body = _body_ext("UNCANCELLATION", "evt_uncancel_001")
    mock_db = _make_empty_supabase()

    with patch("api.routes.webhooks.get_supabase_admin", return_value=mock_db):
        client = TestClient(app, raise_server_exceptions=True)
        response = client.post("/webhooks/revenuecat", content=body, headers=_auth_headers())

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    update_calls = mock_db.table.return_value.update.call_args_list
    assert len(update_calls) >= 1
    payload = update_calls[0][0][0]
    assert payload["cancel_at_period_end"] is False


# ---------------------------------------------------------------------------
# FK violation fallback: user_id not in auth.users → retry with None
# ---------------------------------------------------------------------------

def test_webhook_events_fk_violation_logs_with_null_user_id():
    """INSERT with unknown user_id should catch 23503 FK violation and retry with user_id=None."""
    from fastapi.testclient import TestClient
    from api.app import app

    body = _body_ext("BILLING_ISSUE", "evt_fk_001")
    mock_db = _make_empty_supabase()

    # Make the first .insert().execute() raise APIError 23503,
    # and the second succeed normally.
    _exec_calls = {"n": 0}

    def _insert_execute_side_effect():
        _exec_calls["n"] += 1
        if _exec_calls["n"] == 1:
            raise _RealAPIError({"message": "FK violation", "code": "23503", "details": None, "hint": None})
        return MagicMock(data=[{"id": 1}])

    mock_db.table.return_value.insert.return_value.execute = _insert_execute_side_effect

    with patch("api.routes.webhooks.get_supabase_admin", return_value=mock_db), \
         patch("api.routes.webhooks.APIError", _RealAPIError):
        client = TestClient(app, raise_server_exceptions=True)
        response = client.post("/webhooks/revenuecat", content=body, headers=_auth_headers())

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

    # .insert() should have been called exactly twice
    insert_calls = mock_db.table.return_value.insert.call_args_list
    assert len(insert_calls) == 2

    # Second insert call should have user_id=None
    second_payload = insert_calls[1][0][0]
    assert second_payload["user_id"] is None
    assert second_payload["event_id"] == "evt_fk_001"
    assert second_payload["event_type"] == "BILLING_ISSUE"

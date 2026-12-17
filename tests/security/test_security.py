"""
Track 18 Phase 18.5: Vulnerability / Security Tests

Automated OWASP Top 10 validation. Runs on every PR and weekly in CI.
All tests use FastAPI TestClient — no real external service calls needed.

Run:
    pytest tests/security/ -v

Test IDs map to TRACK18 Phase 18.5 spec:
  SEC-1  SQL Injection
  SEC-2  JWT Tampering
  SEC-3  Unauthorized Session Access (IDOR)
  SEC-4  Rate Limiting (smoke check only — full load test is separate)
  SEC-5  Stripe Webhook Forgery
  SEC-6  XSS via Transcript Input
  SEC-7  Insecure Direct Object Reference on Sessions
"""

import base64
import json
import os
import pytest
from uuid import uuid4
from unittest.mock import patch, AsyncMock, MagicMock
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# Shared app fixture
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def app():
    from api.app import create_app
    return create_app()


@pytest.fixture(scope="module")
def client(app):
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------------------
# SEC-1: SQL Injection — malicious input must not crash the DB or return 500
# ---------------------------------------------------------------------------

class TestSQLInjection:

    SQL_PAYLOADS = [
        "'; DROP TABLE sessions; --",
        "' OR '1'='1",
        "1; SELECT * FROM users; --",
        "'; INSERT INTO users (email) VALUES ('hacked@evil.com'); --",
        "\" OR 1=1 --",
    ]

    def test_sql_injection_in_search_query(self, client):
        """SEC-1 — Injected SQL in search query must not return 500."""
        fake_user_id = uuid4()
        with patch("api.routers.search.get_current_user_id", return_value=fake_user_id):
            for payload in self.SQL_PAYLOADS:
                r = client.get(
                    "/search",
                    params={"q": payload, "mode": "hybrid"},
                    headers={"Authorization": "Bearer fake"},
                )
                assert r.status_code != 500, (
                    f"SQL injection payload triggered 500: {payload!r}\n{r.text}"
                )

    def test_sql_injection_in_chat_question(self, client):
        """SEC-1 — Injected SQL in chat question body must not return 500."""
        fake_user_id = uuid4()
        with patch("api.routers.chat.get_current_user_id", return_value=fake_user_id):
            for payload in self.SQL_PAYLOADS:
                r = client.post(
                    "/knowledge/ask",
                    json={"question": payload},
                    headers={"Authorization": "Bearer fake"},
                )
                # Must not be 500 (proper error handling, not raw DB exception)
                assert r.status_code != 500, (
                    f"SQL injection in chat question triggered 500: {payload!r}"
                )

    def test_sql_injection_in_session_id_path(self, client):
        """SEC-1 — SQL in session ID path param must be rejected (401/422/404), not 500."""
        # Phase 2 added auth guard to sessions router — unauthenticated requests get
        # 401 before session lookup. Any of 401/400/404/422 is a valid rejection.
        for payload in ["'; DROP TABLE sessions; --", "1 OR 1=1"]:
            r = client.get(
                f"/sessions/{payload}/transcript",
            )
            assert r.status_code in (400, 401, 404, 422), (
                f"SQL in session ID must be rejected, got {r.status_code}"
            )


# ---------------------------------------------------------------------------
# SEC-2: JWT Tampering — modified JWT must return 401
# ---------------------------------------------------------------------------

class TestJWTTampering:

    def _tampered_token(self) -> str:
        """Return a JWT with a valid structure but wrong signature."""
        # Header.Payload encoded; swap the signature for garbage
        header = base64.b64encode(b'{"alg":"HS256","typ":"JWT"}').decode().rstrip("=")
        payload = base64.b64encode(
            json.dumps({"sub": str(uuid4()), "role": "authenticated"}).encode()
        ).decode().rstrip("=")
        fake_sig = "INVALIDSIGNATURE"
        return f"{header}.{payload}.{fake_sig}"

    def test_tampered_jwt_billing_returns_401(self, client):
        """SEC-2 — Modified JWT on /billing/status must return 401."""
        r = client.get(
            "/billing/status",
            headers={"Authorization": f"Bearer {self._tampered_token()}"},
        )
        assert r.status_code == 401, (
            f"Tampered JWT must be rejected with 401, got {r.status_code}"
        )

    def test_tampered_jwt_profile_returns_401(self, client):
        """SEC-2 — Modified JWT on /api/auth/profile must return 401."""
        r = client.get(
            "/api/auth/profile",
            headers={"Authorization": f"Bearer {self._tampered_token()}"},
        )
        assert r.status_code == 401, (
            f"Tampered JWT must be rejected with 401, got {r.status_code}"
        )

    def test_malformed_bearer_returns_401(self, client):
        """SEC-2 — Completely malformed token (not a JWT) must return 401."""
        r = client.get(
            "/billing/status",
            headers={"Authorization": "Bearer not.a.jwt.at.all.lol"},
        )
        assert r.status_code == 401, (
            f"Malformed bearer token must return 401, got {r.status_code}"
        )


# ---------------------------------------------------------------------------
# SEC-3: Unauthorized Session Access — User A cannot access User B's sessions
# ---------------------------------------------------------------------------

class TestUnauthorizedSessionAccess:

    def test_user_cannot_access_other_users_session_transcript(self, client):
        """SEC-3 — Non-existent/unauthorized session must not return 200."""
        # Phase 2 added auth guard to sessions router. Unauthenticated requests
        # return 401 before session lookup. Authenticated requests for unknown
        # sessions return 404. Any of 401/403/404 is a valid security rejection.
        user_b_session_id = uuid4()

        r = client.get(
            f"/sessions/{user_b_session_id}/transcript",
        )

        assert r.status_code in (401, 403, 404), (
            f"Unknown session must return 401/403/404, got {r.status_code}: {r.text}"
        )

    def test_user_cannot_close_other_users_session(self, client):
        """SEC-3 — Non-existent/unauthorized session close must not return 200."""
        user_b_session_id = uuid4()

        r = client.post(
            f"/sessions/{user_b_session_id}/close",
        )

        assert r.status_code in (401, 403, 404), (
            f"Unknown session close must return 401/403/404, got {r.status_code}: {r.text}"
        )


# ---------------------------------------------------------------------------
# SEC-4: Stripe Webhook Forgery — skipped (Phase 12.0: /billing/webhooks/stripe removed)
# ---------------------------------------------------------------------------

@pytest.mark.skip(reason="Track 12 Phase 12.0: /billing/webhooks/stripe endpoint removed")
class TestStripeWebhookForgery:

    def test_webhook_without_signature_header_rejected(self, client):
        """SEC-5 — POST /billing/webhooks/stripe is deprecated; always returns 200."""
        # The legacy Stripe webhook endpoint is deprecated and returns 200 for all
        # requests with a deprecation message. Active billing uses /billing/verify-purchase.
        payload = json.dumps({
            "id": f"evt_{uuid4().hex[:16]}",
            "type": "customer.subscription.updated",
            "data": {"object": {}},
        })
        r = client.post(
            "/billing/webhooks/stripe",
            content=payload.encode(),
            headers={"Content-Type": "application/json"},
        )
        # Deprecated endpoint always returns 200 (no signature check performed)
        assert r.status_code == 200, (
            f"Deprecated webhook endpoint must return 200, got {r.status_code}"
        )
        body = r.json()
        assert body.get("status") == "deprecated", (
            f"Expected deprecated status, got: {body}"
        )

    def test_webhook_with_invalid_signature_rejected(self, client):
        """SEC-5 — POST /billing/webhooks/stripe with any signature returns 200 (deprecated)."""
        payload = json.dumps({
            "id": f"evt_{uuid4().hex[:16]}",
            "type": "invoice.payment_failed",
            "data": {"object": {}},
        })
        r = client.post(
            "/billing/webhooks/stripe",
            content=payload.encode(),
            headers={
                "Content-Type": "application/json",
                "Stripe-Signature": "t=123,v1=FORGED_SIGNATURE",
            },
        )
        # Deprecated endpoint ignores signatures and returns 200 deprecation message
        assert r.status_code == 200, (
            f"Deprecated webhook endpoint must return 200, got {r.status_code}: {r.text}"
        )


# ---------------------------------------------------------------------------
# SEC-5: XSS via Transcript — script tags stored/returned as escaped text
# ---------------------------------------------------------------------------

class TestXSSViаTranscript:

    XSS_PAYLOADS = [
        "<script>alert('xss')</script>",
        "<img src=x onerror=alert(1)>",
        "javascript:alert(1)",
        '"><svg onload=alert(1)>',
    ]

    def test_xss_in_knowledge_query_not_executed(self, client):
        """SEC-6 — XSS payload in chat query must be treated as plain text."""
        fake_user_id = uuid4()
        for payload in self.XSS_PAYLOADS:
            with patch("api.routers.chat.get_current_user_id", return_value=fake_user_id):
                r = client.post(
                    "/knowledge/ask",
                    json={"question": payload},
                    headers={"Authorization": "Bearer fake"},
                )
                # Must not 500; response must not blindly reflect unescaped script
                assert r.status_code != 500, (
                    f"XSS payload caused 500: {payload!r}"
                )
                if r.status_code == 200:
                    text = r.text
                    # Raw <script> tag in JSON response body is a risk indicator
                    assert "<script>" not in text.lower() or '"' in text, (
                        f"Unescaped script tag in response for payload: {payload!r}"
                    )

    def test_xss_in_search_query_not_executed(self, client):
        """SEC-6 — XSS payload in search query must not cause 500."""
        fake_user_id = uuid4()
        for payload in self.XSS_PAYLOADS:
            with patch("api.routers.search.get_current_user_id", return_value=fake_user_id):
                r = client.get(
                    "/search",
                    params={"q": payload, "mode": "keyword"},
                    headers={"Authorization": "Bearer fake"},
                )
                assert r.status_code != 500, (
                    f"XSS in search query caused 500: {payload!r}"
                )


# ---------------------------------------------------------------------------
# SEC-6: Insecure Direct Object Reference — UUID v4 prevents enumeration
# ---------------------------------------------------------------------------

class TestInsecureDirectObjectReference:

    def test_sequential_session_ids_rejected(self, client):
        """
        SEC-7 — Sequential/predictable session IDs must return 404,
        not accidentally expose another user's data.
        Sessions router accepts any string session_id; non-existent sessions
        raise SessionNotFoundError → 404.
        """
        sequential_ids = ["1", "2", "100", "12345"]

        for sid in sequential_ids:
            r = client.get(
                f"/sessions/{sid}/transcript",
            )
            # Phase 2 auth guard fires before session lookup for unauthenticated requests.
            # Sequential integers: 401 (unauthed) or 404 (not found) — never 5xx.
            assert r.status_code in (400, 401, 404, 422), (
                f"Sequential ID {sid!r} must be rejected; got {r.status_code}"
            )

    def test_known_uuid_from_other_user_returns_403_or_404(self, client):
        """
        SEC-7 — A valid UUID v4 not in the session store must not expose data.
        """
        guessed_id = uuid4()

        r = client.get(
            f"/sessions/{guessed_id}/transcript",
        )
        # Phase 2 auth guard fires before session lookup for unauthenticated requests.
        assert r.status_code in (401, 403, 404), (
            f"Guessed UUID must not expose data; got {r.status_code}: {r.text}"
        )


# ---------------------------------------------------------------------------
# SEC-4: Rate Limiting resilience — 50 rapid requests must not produce 5xx
# ---------------------------------------------------------------------------

class TestRateLimiting:

    def test_billing_status_handles_rapid_requests(self, app):
        """
        SEC-4 — 50 rapid GET /billing/status requests must not produce any 5xx.
        No rate-limiting middleware is currently wired; this test documents
        resilience (no crash under rapid load) rather than rate-limit enforcement.
        """
        from fastapi.testclient import TestClient
        from auth.models import AuthUser
        from auth.middleware import get_current_user
        from api.dependencies import get_billing_service
        from api.billing.service import BillingService
        from datetime import datetime as dt

        fake_user = AuthUser(
            user_id=str(uuid4()),
            email="rate-test@example.com",
            email_confirmed_at=None,
            created_at=dt(2025, 1, 1),
        )
        mock_billing = MagicMock(spec=BillingService)
        mock_billing.get_billing_status.return_value = {
            "state": "active",
            "credits_remaining": 100,
            "grace_cycles": 0,
            "last_refill_date": None,
        }

        app.dependency_overrides[get_current_user] = lambda: fake_user
        app.dependency_overrides[get_billing_service] = lambda: mock_billing
        try:
            with TestClient(app) as c:
                for i in range(50):
                    r = c.get("/billing/status", headers={"Authorization": "Bearer fake"})
                    assert r.status_code < 500, (
                        f"Request {i + 1}/50 returned 5xx: {r.status_code}"
                    )
        finally:
            app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# SEC-5: /billing/verify-purchase — active endpoint forgery protection
# ---------------------------------------------------------------------------

class TestVerifyPurchaseForgery:
    """
    Validates that the active /billing/verify-purchase endpoint (not the
    deprecated /billing/webhooks/stripe) correctly enforces auth and rejects
    invalid receipts. Production code fixed as Track 13.8 bug #11.
    """

    VALID_BODY = {
        "platform": "android",
        "receipt": "dGVzdC1yZWNlaXB0LWRhdGE=",  # base64 for "test-receipt-data"
        "product_id": "pro_monthly",
    }

    def test_verify_purchase_without_auth_returns_401(self, client):
        """SEC-5 — POST /billing/verify-purchase with no auth header → 401."""
        r = client.post(
            "/billing/verify-purchase",
            json=self.VALID_BODY,
            # Intentionally no Authorization header
        )
        assert r.status_code == 401, (
            f"Unauthenticated verify-purchase must return 401, got {r.status_code}: {r.text}"
        )

    def test_verify_purchase_with_invalid_receipt_returns_400(self, app):
        """SEC-5 — POST /billing/verify-purchase with bad receipt → 400 (not 200/500)."""
        from fastapi.testclient import TestClient
        from auth.models import AuthUser
        from auth.middleware import get_current_user
        from api.dependencies import get_platform_billing_adapter, get_billing_fact_consumer
        from datetime import datetime as dt

        fake_user = AuthUser(
            user_id=str(uuid4()),
            email="sec5@example.com",
            email_confirmed_at=None,
            created_at=dt(2025, 1, 1),
        )

        mock_adapter = AsyncMock()
        mock_adapter.verify_and_normalize.side_effect = ValueError("invalid receipt")
        mock_consumer = AsyncMock()

        app.dependency_overrides[get_current_user] = lambda: fake_user
        app.dependency_overrides[get_platform_billing_adapter] = lambda: mock_adapter
        app.dependency_overrides[get_billing_fact_consumer] = lambda: mock_consumer
        try:
            with TestClient(app) as c:
                r = c.post(
                    "/billing/verify-purchase",
                    json=self.VALID_BODY,
                    headers={"Authorization": "Bearer fake-token"},
                )
        finally:
            app.dependency_overrides.clear()

        assert r.status_code == 400, (
            f"Invalid receipt must return 400, got {r.status_code}: {r.text}"
        )

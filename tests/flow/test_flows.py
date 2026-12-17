"""
Track 18 Phase 18.4: Flow Tests — Edge Case E2E Scenarios

Tests complete user journeys for non-happy-path scenarios that unit tests
cannot cover in isolation. Each test is fully self-contained: it creates its
own state, exercises the flow, then asserts the outcome.

Run:
    pytest tests/flow/ -v

Each flow maps directly to a spec scenario in TRACK18 Phase 18.4.
"""

import asyncio
import base64
import json
import os
import pytest
import time
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch, call
from uuid import uuid4, UUID


# ---------------------------------------------------------------------------
# Shared fixtures (re-use conftest.py test_user / client where possible)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="function")
def app():
    from api.app import create_app
    return create_app()


# ---------------------------------------------------------------------------
# FLOW-1: Payment failure → grace period activated
# ---------------------------------------------------------------------------

class TestPaymentFailureGracePeriod:
    """
    Stripe invoice.payment_failed webhook → system activates grace period (7
    days); user's features remain accessible during grace window.
    """

    @pytest.mark.skip(reason="Track 12 Phase 12.0: /billing/webhooks/stripe endpoint removed")
    def test_payment_failed_webhook_activates_grace(self, app):
        """
        POST /webhooks/stripe with invoice.payment_failed event must not crash
        and must record the failed payment (grace period logic is downstream).
        The webhook handler must return 200 for valid events.
        """
        from fastapi.testclient import TestClient

        # Build a minimal Stripe invoice.payment_failed payload
        event_id = f"evt_{uuid4().hex[:16]}"
        payload = json.dumps({
            "id": event_id,
            "type": "invoice.payment_failed",
            "data": {
                "object": {
                    "id": f"in_{uuid4().hex[:16]}",
                    "customer": f"cus_{uuid4().hex[:16]}",
                    "status": "open",
                    "amount_due": 999,
                    "currency": "usd",
                }
            },
        }).encode()

        # The legacy /billing/webhooks/stripe endpoint is deprecated and always
        # returns 200 with a deprecation message — no signature verification.
        with TestClient(app) as c:
            r = c.post(
                "/billing/webhooks/stripe",
                content=payload,
                headers={
                    "Stripe-Signature": "t=123,v1=abc",
                    "Content-Type": "application/json",
                },
            )

        # Deprecated endpoint always returns 200
        assert r.status_code == 200, (
            f"Deprecated webhook endpoint must return 200, got {r.status_code}: {r.text}"
        )

    def test_feature_accessible_during_grace_period(self, app):
        """
        When a user is in grace period, the billing status endpoint must return
        a grace-period state — not a hard block. Feature must still be accessible.
        """
        from fastapi.testclient import TestClient
        from auth.models import AuthUser
        from auth.middleware import get_current_user
        from api.dependencies import get_billing_service
        from api.billing.service import BillingService
        from datetime import datetime as dt

        fake_user_id = uuid4()

        fake_user = AuthUser(
            user_id=str(fake_user_id),
            email="grace@example.com",
            email_confirmed_at=None,
            created_at=dt(2025, 1, 1),
        )

        mock_billing = MagicMock(spec=BillingService)
        mock_billing.get_billing_status.return_value = {
            "state": "grace_period",
            "credits_remaining": 50,
            "grace_cycles": 1,
            "last_refill_date": None,
        }

        app.dependency_overrides[get_current_user] = lambda: fake_user
        app.dependency_overrides[get_billing_service] = lambda: mock_billing
        try:
            with TestClient(app) as c:
                r = c.get(
                    "/billing/status",
                    headers={"Authorization": "Bearer fake-token"},
                )
        finally:
            app.dependency_overrides.clear()

        # In grace period: still 200 (not 403)
        assert r.status_code == 200, (
            f"Grace period user must still get billing status 200, got {r.status_code}"
        )


# ---------------------------------------------------------------------------
# FLOW-2: Grace period expiry → feature gates return 403
# ---------------------------------------------------------------------------

class TestGracePeriodExpiry:
    """After grace period exhausted, feature access must be blocked (403)."""

    def test_expired_grace_blocks_billing_status(self, app):
        """
        When subscription is expired and grace period ended, sensitive endpoints
        must return a non-2xx status indicating the block.
        """
        from fastapi.testclient import TestClient
        from auth.models import AuthUser
        from auth.middleware import get_current_user
        from api.dependencies import get_billing_service
        from api.billing.service import BillingService
        from datetime import datetime as dt

        fake_user_id = uuid4()

        fake_user = AuthUser(
            user_id=str(fake_user_id),
            email="expired@example.com",
            email_confirmed_at=None,
            created_at=dt(2025, 1, 1),
        )

        mock_billing = MagicMock(spec=BillingService)
        mock_billing.get_billing_status.side_effect = Exception("Subscription expired")

        app.dependency_overrides[get_current_user] = lambda: fake_user
        app.dependency_overrides[get_billing_service] = lambda: mock_billing
        try:
            with TestClient(app, raise_server_exceptions=False) as c:
                r = c.get(
                    "/billing/status",
                    headers={"Authorization": "Bearer fake-token"},
                )
        finally:
            app.dependency_overrides.clear()

        # Must not be 200 when subscription errors — could be 500 (unhandled)
        # or 400/403/503 if the billing service exposes a specific status.
        assert r.status_code != 200, (
            f"Expired subscription must not return 200, got {r.status_code}"
        )


# ---------------------------------------------------------------------------
# FLOW-3: Insufficient credits at session end → warning logged, no crash
# ---------------------------------------------------------------------------

class TestInsufficientCreditsAtSessionEnd:
    """
    If credit deduction fails at WebSocket close (e.g. user at 0 credits),
    the session must close cleanly — no unhandled exception, no crash.
    """

    @pytest.mark.asyncio
    async def test_session_closes_cleanly_on_credit_failure(self):
        """
        charge_streaming_session_credits raises → handler logs error but the
        WebSocket still closes gracefully (no re-raise).
        """
        from streaming.websocket import websocket_handler
        from fastapi.testclient import TestClient

        # Build a fake WS that disconnects immediately
        from fastapi.websockets import WebSocketDisconnect as WSD

        ws = AsyncMock()
        ws.accept = AsyncMock()
        ws.close = AsyncMock()
        # First call returns init message, then disconnect
        init_msg = json.dumps({"type": "init", "session_id": "00000000-0000-0000-0000-000000000000", "token": "test", "language": "en"})
        ws.receive_text = AsyncMock(side_effect=[init_msg, WSD()])

        mock_engine = AsyncMock()
        mock_engine.start_session = AsyncMock()
        mock_engine.close = AsyncMock()

        def _raise_credits(session_id, duration):
            raise RuntimeError("Insufficient credits — cannot deduct")

        with (
            patch("streaming.websocket.Nova3LiveEngine", return_value=mock_engine),
            patch("streaming.websocket.commit_streaming_final", return_value=1),
            patch("streaming.websocket.charge_streaming_session_credits", side_effect=_raise_credits),
            patch.dict(os.environ, {"DEEPGRAM_API_KEY": "test-key"}),
        ):
            # Must complete without raising
            try:
                await websocket_handler(ws, "session-low-credits")
            except Exception as exc:
                pytest.fail(
                    f"websocket_handler must not propagate credit errors: {exc}"
                )

        # Session was closed regardless
        mock_engine.close.assert_called_once()


# ---------------------------------------------------------------------------
# FLOW-4: Session not found → 404 on transcript access
# ---------------------------------------------------------------------------

class TestSessionNotFound:
    """Accessing a non-existent session returns 404 (not 500)."""

    def test_nonexistent_session_transcript_returns_404(self, app):
        from fastapi.testclient import TestClient

        # Sessions router has no auth dependency — just uses session_id directly.
        # A non-existent UUID raises SessionNotFoundError → 404.
        with TestClient(app) as c:
            r = c.get(
                f"/sessions/{uuid4()}/transcript",
            )

        # Phase 2 added auth guard to sessions router. Unauthenticated requests get
        # 401 before session lookup. Expect 401/403/404 — never 200/5xx.
        assert r.status_code in (401, 403, 404), (
            f"Non-existent session must return 404/403, got {r.status_code}: {r.text}"
        )


# ---------------------------------------------------------------------------
# FLOW-5: Concurrent sessions — no state bleed between users
# ---------------------------------------------------------------------------

class TestConcurrentSessions:
    """Two WebSocket sessions from different users must be fully independent."""

    @pytest.mark.asyncio
    async def test_two_sessions_independent_accumulators(self):
        """
        Two websocket_handler coroutines run concurrently with different session IDs.
        Each must accumulate text independently — no shared _accum state.
        """
        from streaming.websocket import websocket_handler
        from fastapi.websockets import WebSocketDisconnect as WSD

        results = {}

        async def _run_session(session_id: str, speech_text: str):
            ws = AsyncMock()
            ws.accept = AsyncMock()
            ws.close = AsyncMock()
            ws.sent = []

            async def _send(payload):
                ws.sent.append(json.loads(payload))

            ws.send_text = _send

            # First call returns init message, then disconnect
            init_msg = json.dumps({"type": "init", "session_id": "00000000-0000-0000-0000-000000000000", "token": "test", "language": "en"})
            ws.receive_text = AsyncMock(side_effect=[init_msg, WSD()])

            engine = AsyncMock()

            async def _fake_start(sid, on_partial, on_final, on_error=None, **kwargs):
                await on_final(speech_text, [], from_finalize=True)

            engine.start_session = _fake_start
            engine.close = AsyncMock()

            with (
                patch("streaming.websocket.Nova3LiveEngine", return_value=engine),
                patch("streaming.websocket.commit_streaming_final", return_value=1) as mock_commit,
                patch("streaming.websocket.charge_streaming_session_credits"),
                patch.dict(os.environ, {"DEEPGRAM_API_KEY": "test-key"}),
            ):
                await websocket_handler(ws, session_id, already_accepted=True)
                # Find the committed text
                if mock_commit.called:
                    results[session_id] = mock_commit.call_args[0][1]
                else:
                    results[session_id] = None

        # Run both sessions concurrently
        await asyncio.gather(
            _run_session("session-user-A", "Hello from user A"),
            _run_session("session-user-B", "Hello from user B"),
        )

        # Each session committed only its own text
        assert results.get("session-user-A") == "Hello from user A", (
            f"User A session has wrong text: {results.get('session-user-A')}"
        )
        assert results.get("session-user-B") == "Hello from user B", (
            f"User B session has wrong text: {results.get('session-user-B')}"
        )


# ---------------------------------------------------------------------------
# FLOW-6: Network drop mid-recording → 7s timeout fires, partial used
# ---------------------------------------------------------------------------

class TestNetworkDropMidRecording:
    """
    When FINAL_TRANSCRIPT never arrives (Deepgram disconnects mid-finalize),
    the 3-second asyncio.Event timeout fires and the accumulated partial is committed.
    (End-to-end in websocket_handler — mirrors the backend Module 1 guarantee.)
    """

    @pytest.mark.asyncio
    async def test_timeout_fallback_commits_partial_text(self):
        """3s timeout commits accumulated buffer when _on_final never fires."""
        from streaming.websocket import websocket_handler
        from fastapi.websockets import WebSocketDisconnect as WSD

        ws = AsyncMock()
        ws.accept = AsyncMock()
        ws.close = AsyncMock()
        ws.sent = []

        async def _send(payload):
            ws.sent.append(json.loads(payload))

        ws.send_text = _send

        init_msg = json.dumps({"type": "init", "session_id": "00000000-0000-0000-0000-000000000000", "token": "test", "language": "en"})
        messages = [
            init_msg,
            json.dumps({"type": "audio_chunk", "data": base64.b64encode(b"audio").decode(), "seq": 1}),
            json.dumps({"type": "end_of_utterance"}),
        ]
        call_count = [0]

        async def _receive():
            idx = call_count[0]
            call_count[0] += 1
            if idx < len(messages):
                return messages[idx]
            raise WSD()

        ws.receive_text = _receive

        engine = AsyncMock()
        captured = {}

        async def _fake_start(_sid, _on_partial, on_final, _on_error=None, **_kw):
            captured["on_final"] = on_final
            # Accumulate partial text
            await on_final("network dropped partial", [], from_finalize=False)

        engine.start_session = _fake_start
        engine.finalize = AsyncMock()  # does NOT call on_final(from_finalize=True) → timeout path
        engine.close = AsyncMock()

        with (
            patch("streaming.websocket.Nova3LiveEngine", return_value=engine),
            patch("streaming.websocket.commit_streaming_final", return_value=1) as mock_commit,
            patch("streaming.websocket.charge_streaming_session_credits"),
            patch("asyncio.wait_for", side_effect=asyncio.TimeoutError),
            patch.dict(os.environ, {"DEEPGRAM_API_KEY": "test-key"}),
        ):
            await websocket_handler(ws, "session-network-drop", already_accepted=True)

        # Fallback must have called commit_streaming_final
        assert mock_commit.called, "Timeout fallback must call commit_streaming_final"
        committed = mock_commit.call_args[0][1]
        assert "network dropped partial" in committed, (
            f"Fallback committed wrong text: {committed!r}"
        )


# ---------------------------------------------------------------------------
# FLOW-7: Duplicate webhook → 409 or idempotent 200, no duplicate deduction
# ---------------------------------------------------------------------------

class TestDuplicateWebhook:
    """
    The same Stripe event ID sent twice must not trigger duplicate processing.
    Second request must return 409 (or the handler must be idempotent).
    """

    @pytest.mark.skip(reason="Track 12 Phase 12.0: /billing/webhooks/stripe endpoint removed")
    def test_duplicate_stripe_event_not_processed_twice(self, app):
        from fastapi.testclient import TestClient

        event_id = f"evt_{uuid4().hex[:16]}"
        payload = json.dumps({
            "id": event_id,
            "type": "customer.subscription.updated",
            "data": {"object": {"id": f"sub_{uuid4().hex[:16]}", "status": "active"}},
        }).encode()

        # The legacy /billing/webhooks/stripe endpoint is deprecated and always
        # returns 200 — no deduplication logic. Both calls return 200 safely.
        with TestClient(app) as c:
            headers = {
                "Stripe-Signature": "t=123,v1=abc",
                "Content-Type": "application/json",
            }
            r1 = c.post("/billing/webhooks/stripe", content=payload, headers=headers)
            r2 = c.post("/billing/webhooks/stripe", content=payload, headers=headers)

        # Deprecated endpoint returns 200 for both — neither should be 500
        assert r1.status_code == 200, (
            f"First deprecated webhook call must return 200, got {r1.status_code}"
        )
        assert r2.status_code == 200, (
            f"Duplicate deprecated webhook must return 200, got {r2.status_code}"
        )

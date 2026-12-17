"""
Tests for api.entitlements.feature_gate (Track 8, Phase 8.1).

Tests the two public entry points:
  gate_feature()    — standalone call with pre-resolved user_id
  require_feature() — FastAPI dependency factory
"""

import pytest
from uuid import UUID, uuid4
from datetime import datetime
from unittest.mock import patch

from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient
from fastapi import HTTPException

from api.entitlements.feature_gate import gate_feature, require_feature
from api.entitlements.models import (
    FeatureId,
    EnforcementDecision,
    EnforcementMode,
    EnforcementSurface,
    ReasonCode,
    UIMessage,
)
from auth.models import AuthUser


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _allowed_decision(feature: FeatureId = FeatureId.VOICE_TRANSCRIPTION) -> EnforcementDecision:
    return EnforcementDecision(
        allowed=True,
        mode=EnforcementMode.FULL,
        feature=feature,
        throttle_factor=1.0,
        reason_code=ReasonCode.STATE_ACTIVE,
        ui_message=UIMessage.NORMAL.value,
    )


def _denied_decision(
    feature: FeatureId = FeatureId.DOCUMENT_QA,
    ui_message: str = "upgrade required",
) -> EnforcementDecision:
    return EnforcementDecision(
        allowed=False,
        mode=EnforcementMode.DENIED,
        feature=feature,
        throttle_factor=0.0,
        reason_code=ReasonCode.FEATURE_DISABLED_BY_PLAN,
        ui_message=ui_message,
    )


# ---------------------------------------------------------------------------
# gate_feature() — standalone call
# ---------------------------------------------------------------------------

class TestGateFeature:
    """Tests for the standalone gate_feature() function."""

    def test_allowed_decision_returns_decision_object(self):
        decision = _allowed_decision()
        user_id = uuid4()
        with patch(
            "api.entitlements.feature_gate.RuntimeEnforcer.assert_feature_allowed",
            return_value=decision,
        ):
            result = gate_feature(user_id, FeatureId.VOICE_TRANSCRIPTION)
        assert result.allowed is True
        assert result.mode == EnforcementMode.FULL

    def test_denied_plan_raises_403(self):
        """Generic denied decision without payment/lock keywords → 403."""
        decision = _denied_decision(ui_message="upgrade required")
        user_id = uuid4()
        with patch(
            "api.entitlements.feature_gate.RuntimeEnforcer.assert_feature_allowed",
            return_value=decision,
        ):
            with pytest.raises(HTTPException) as exc_info:
                gate_feature(user_id, FeatureId.DOCUMENT_QA)
        assert exc_info.value.status_code == 403

    def test_denied_subscription_required_raises_402(self):
        """'subscription required' in ui_message → 402 Payment Required."""
        decision = _denied_decision(ui_message="subscription required")
        user_id = uuid4()
        with patch(
            "api.entitlements.feature_gate.RuntimeEnforcer.assert_feature_allowed",
            return_value=decision,
        ):
            with pytest.raises(HTTPException) as exc_info:
                gate_feature(user_id, FeatureId.DOCUMENT_QA)
        assert exc_info.value.status_code == 402

    def test_denied_payment_keyword_raises_402(self):
        decision = _denied_decision(ui_message="payment issue — renew subscription")
        user_id = uuid4()
        with patch(
            "api.entitlements.feature_gate.RuntimeEnforcer.assert_feature_allowed",
            return_value=decision,
        ):
            with pytest.raises(HTTPException) as exc_info:
                gate_feature(user_id, FeatureId.DOCUMENT_QA)
        assert exc_info.value.status_code == 402

    def test_denied_credits_keyword_raises_402(self):
        decision = _denied_decision(ui_message="credits exhausted")
        user_id = uuid4()
        with patch(
            "api.entitlements.feature_gate.RuntimeEnforcer.assert_feature_allowed",
            return_value=decision,
        ):
            with pytest.raises(HTTPException) as exc_info:
                gate_feature(user_id, FeatureId.DOCUMENT_QA)
        assert exc_info.value.status_code == 402

    def test_denied_account_restricted_raises_423(self):
        decision = _denied_decision(ui_message="account restricted")
        user_id = uuid4()
        with patch(
            "api.entitlements.feature_gate.RuntimeEnforcer.assert_feature_allowed",
            return_value=decision,
        ):
            with pytest.raises(HTTPException) as exc_info:
                gate_feature(user_id, FeatureId.DOCUMENT_QA)
        assert exc_info.value.status_code == 423

    def test_denied_account_locked_raises_423(self):
        decision = _denied_decision(ui_message="account locked — contact support")
        user_id = uuid4()
        with patch(
            "api.entitlements.feature_gate.RuntimeEnforcer.assert_feature_allowed",
            return_value=decision,
        ):
            with pytest.raises(HTTPException) as exc_info:
                gate_feature(user_id, FeatureId.DOCUMENT_QA)
        assert exc_info.value.status_code == 423

    def test_detail_contains_enforcement_dict(self):
        """HTTPException.detail should be the EnforcementDecision dict."""
        decision = _denied_decision(ui_message="upgrade required")
        user_id = uuid4()
        with patch(
            "api.entitlements.feature_gate.RuntimeEnforcer.assert_feature_allowed",
            return_value=decision,
        ):
            with pytest.raises(HTTPException) as exc_info:
                gate_feature(user_id, FeatureId.DOCUMENT_QA)
        detail = exc_info.value.detail
        assert isinstance(detail, dict)
        assert detail["allowed"] is False
        assert "feature" in detail
        assert "reason_code" in detail

    def test_websocket_surface_passed_through(self):
        """EnforcementSurface.WEBSOCKET is forwarded to the enforcer."""
        decision = _allowed_decision()
        user_id = uuid4()
        captured: dict = {}

        def mock_assert(*, user_id, feature, context):
            captured["surface"] = context.surface
            return decision

        with patch(
            "api.entitlements.feature_gate.RuntimeEnforcer.assert_feature_allowed",
            side_effect=mock_assert,
        ):
            gate_feature(user_id, FeatureId.REALTIME_STREAMING, EnforcementSurface.WEBSOCKET)

        assert captured["surface"] == EnforcementSurface.WEBSOCKET

    def test_rest_surface_is_default(self):
        decision = _allowed_decision()
        user_id = uuid4()
        captured: dict = {}

        def mock_assert(*, user_id, feature, context):
            captured["surface"] = context.surface
            return decision

        with patch(
            "api.entitlements.feature_gate.RuntimeEnforcer.assert_feature_allowed",
            side_effect=mock_assert,
        ):
            gate_feature(user_id, FeatureId.VOICE_TRANSCRIPTION)

        assert captured["surface"] == EnforcementSurface.REST


# ---------------------------------------------------------------------------
# require_feature() — FastAPI dependency factory
# ---------------------------------------------------------------------------

class TestRequireFeature:
    """Tests for the require_feature() FastAPI dependency factory."""

    def _make_current_user(self, user_id: UUID | None = None) -> AuthUser:
        return AuthUser(
            user_id=str(user_id or uuid4()),
            email="test@example.com",
            email_confirmed_at=None,
            created_at=datetime(2025, 1, 1),
        )

    def test_factory_returns_callable(self):
        dep = require_feature(FeatureId.VOICE_TRANSCRIPTION)
        assert callable(dep)

    def test_allowed_returns_enforcement_decision(self):
        decision = _allowed_decision()
        current_user = self._make_current_user()
        dep = require_feature(FeatureId.VOICE_TRANSCRIPTION)
        with patch(
            "api.entitlements.feature_gate.RuntimeEnforcer.assert_feature_allowed",
            return_value=decision,
        ):
            result = dep(current_user=current_user)
        assert result.allowed is True

    def test_denied_raises_http_exception(self):
        decision = _denied_decision(ui_message="upgrade required")
        current_user = self._make_current_user()
        dep = require_feature(FeatureId.DOCUMENT_QA)
        with patch(
            "api.entitlements.feature_gate.RuntimeEnforcer.assert_feature_allowed",
            return_value=decision,
        ):
            with pytest.raises(HTTPException):
                dep(current_user=current_user)

    def test_denied_status_code_propagated(self):
        decision = _denied_decision(ui_message="subscription required")
        current_user = self._make_current_user()
        dep = require_feature(FeatureId.DOCUMENT_QA)
        with patch(
            "api.entitlements.feature_gate.RuntimeEnforcer.assert_feature_allowed",
            return_value=decision,
        ):
            with pytest.raises(HTTPException) as exc_info:
                dep(current_user=current_user)
        assert exc_info.value.status_code == 402

    def test_different_features_create_independent_deps(self):
        dep_voice = require_feature(FeatureId.VOICE_TRANSCRIPTION)
        dep_qa = require_feature(FeatureId.DOCUMENT_QA)
        assert dep_voice is not dep_qa

    def test_gate_name_reflects_feature(self):
        dep = require_feature(FeatureId.REALTIME_STREAMING)
        inner = dep.__wrapped__ if hasattr(dep, "__wrapped__") else dep
        assert "realtime_streaming" in inner.__name__

    def test_voice_transcription_gate_name(self):
        dep = require_feature(FeatureId.VOICE_TRANSCRIPTION)
        assert "voice_transcription" in dep.__name__

    def test_user_id_extracted_from_auth_user(self):
        """Verify AuthUser.user_id is correctly resolved to UUID by the enforcer."""
        fixed_user_id = uuid4()
        decision = _allowed_decision()
        captured: dict = {}

        def mock_assert(*, user_id, feature, context):
            captured["user_id"] = user_id
            return decision

        dep = require_feature(FeatureId.VOICE_TRANSCRIPTION)
        with patch(
            "api.entitlements.feature_gate.RuntimeEnforcer.assert_feature_allowed",
            side_effect=mock_assert,
        ):
            dep(current_user=AuthUser(
                user_id=str(fixed_user_id),
                email="x@y.com",
                email_confirmed_at=None,
                created_at=datetime(2025, 1, 1),
            ))

        assert captured["user_id"] == fixed_user_id


# ---------------------------------------------------------------------------
# DI-chain integration — require_feature() wired into a real FastAPI app
# ---------------------------------------------------------------------------

class TestRequireFeatureDIChain:
    """
    BUG-12 regression tests.

    Verify that require_feature() resolves AuthUser (not a plain dict) from
    get_current_user and correctly extracts user_id via attribute access.
    Uses a minimal inline FastAPI app + TestClient so the full Depends chain
    runs as it does in production.
    """

    def _make_app_with_gate(self, feature: FeatureId, mock_decision: EnforcementDecision):
        """
        Build a minimal FastAPI app with one route protected by require_feature().
        Returns (app, fake_user_id).
        """
        from fastapi import FastAPI
        from api.middleware.auth import get_current_user

        fake_user_id = uuid4()
        fake_user = AuthUser(
            user_id=str(fake_user_id),
            email="di-test@example.com",
            email_confirmed_at=None,
            created_at=datetime(2025, 1, 1),
        )

        app = FastAPI()
        router = APIRouter()

        @router.get("/guarded")
        def guarded_route(
            _gate: EnforcementDecision = Depends(require_feature(feature)),
        ):
            return {"ok": True}

        app.include_router(router)
        app.dependency_overrides[get_current_user] = lambda: fake_user
        return app, fake_user_id, mock_decision

    def test_di_chain_access_granted_returns_200(self):
        """Full DI: AuthUser injected → gate resolves UUID via .user_id → 200."""
        decision = _allowed_decision(FeatureId.VOICE_TRANSCRIPTION)
        app, _, _ = self._make_app_with_gate(FeatureId.VOICE_TRANSCRIPTION, decision)

        with patch(
            "api.entitlements.feature_gate.RuntimeEnforcer.assert_feature_allowed",
            return_value=decision,
        ):
            with TestClient(app) as c:
                r = c.get("/guarded")
        assert r.status_code == 200

    def test_di_chain_access_denied_returns_403_not_type_error(self):
        """Full DI: denied decision raises 403, not TypeError from dict subscript."""
        decision = _denied_decision(FeatureId.VOICE_TRANSCRIPTION, ui_message="upgrade required")
        app, _, _ = self._make_app_with_gate(FeatureId.VOICE_TRANSCRIPTION, decision)

        with patch(
            "api.entitlements.feature_gate.RuntimeEnforcer.assert_feature_allowed",
            return_value=decision,
        ):
            with TestClient(app, raise_server_exceptions=False) as c:
                r = c.get("/guarded")
        # BUG-12 regression: before fix this would 500 with TypeError;
        # after fix it must be 403.
        assert r.status_code == 403

    def test_di_chain_payment_denied_returns_402(self):
        """Full DI: credits-exhausted decision → 402 via full DI chain."""
        decision = _denied_decision(FeatureId.VOICE_TRANSCRIPTION, ui_message="credits exhausted")
        app, _, _ = self._make_app_with_gate(FeatureId.VOICE_TRANSCRIPTION, decision)

        with patch(
            "api.entitlements.feature_gate.RuntimeEnforcer.assert_feature_allowed",
            return_value=decision,
        ):
            with TestClient(app, raise_server_exceptions=False) as c:
                r = c.get("/guarded")
        assert r.status_code == 402

    def test_di_chain_user_id_forwarded_correctly(self):
        """Full DI: user_id from AuthUser.user_id is forwarded as UUID to enforcer."""
        from api.middleware.auth import get_current_user

        fixed_user_id = uuid4()
        fake_user = AuthUser(
            user_id=str(fixed_user_id),
            email="di-test@example.com",
            email_confirmed_at=None,
            created_at=datetime(2025, 1, 1),
        )

        from fastapi import FastAPI
        app = FastAPI()
        router = APIRouter()

        @router.get("/guarded")
        def guarded_route(
            _gate: EnforcementDecision = Depends(
                require_feature(FeatureId.VOICE_TRANSCRIPTION)
            ),
        ):
            return {"ok": True}

        app.include_router(router)
        app.dependency_overrides[get_current_user] = lambda: fake_user

        captured: dict = {}

        def mock_assert(*, user_id, feature, context):
            captured["user_id"] = user_id
            return _allowed_decision()

        with patch(
            "api.entitlements.feature_gate.RuntimeEnforcer.assert_feature_allowed",
            side_effect=mock_assert,
        ):
            with TestClient(app) as c:
                c.get("/guarded")

        assert captured["user_id"] == fixed_user_id

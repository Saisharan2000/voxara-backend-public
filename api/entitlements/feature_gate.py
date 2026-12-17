"""
Feature gating — FastAPI dependency factory (Track 8, Phase 8.1).

Two entry points:
  gate_feature()    — standalone call for routes where user_id is already known
                       (WebSocket handlers, routers using get_current_user_id)
  require_feature() — FastAPI dependency factory for routes using get_current_user

Usage (dependency injection)::

    from api.entitlements.feature_gate import require_feature
    from api.entitlements.models import FeatureId

    @router.post("/dictation")
    def dictation(
        _gate: EnforcementDecision = Depends(require_feature(FeatureId.VOICE_TRANSCRIPTION)),
        current_user: dict = Depends(get_current_user),
    ):
        user_id = UUID(current_user["user_id"])
        ...

Usage (standalone, e.g. WebSocket)::

    from api.entitlements.feature_gate import gate_feature
    from api.entitlements.models import FeatureId, EnforcementSurface

    user_id = await authenticate_websocket(token)
    gate_feature(user_id, FeatureId.REALTIME_STREAMING, EnforcementSurface.WEBSOCKET)
    # raises HTTPException(403/402/423) if denied
"""

from uuid import UUID
from fastapi import Depends, HTTPException
from .enforcer import RuntimeEnforcer
from .models import FeatureId, EnforcementContext, EnforcementSurface, EnforcementDecision
from api.middleware.auth import get_current_user
from auth.models import AuthUser


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _decision_to_http_status(decision: EnforcementDecision) -> int:
    """
    Map a denied EnforcementDecision to the most semantically correct HTTP
    status code.

    402 — feature locked behind payment / credits exhausted
    423 — account administratively locked or abuse-blocked
    403 — feature not in user’s plan (upgrade required)
    """
    ui = decision.ui_message.lower()
    if "payment" in ui or "credits" in ui or "subscription required" in ui:
        return 402
    if "locked" in ui or "restricted" in ui:
        return 423
    return 403


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def gate_feature(
    user_id: UUID,
    feature: FeatureId,
    surface: EnforcementSurface = EnforcementSurface.REST,
) -> EnforcementDecision:
    """
    Enforce feature access for an already-resolved user_id.

    Suitable for:
    - WebSocket handlers (auth done via message; no FastAPI Depends available)
    - Routers that obtain user_id via get_current_user_id before business logic

    Returns the EnforcementDecision when access is allowed.
    Raises HTTPException(402/403/423) when access is denied.
    """
    enforcer = RuntimeEnforcer()
    context = EnforcementContext(surface=surface)
    decision = enforcer.assert_feature_allowed(
        user_id=user_id,
        feature=feature,
        context=context,
    )
    if decision.denied:
        raise HTTPException(
            status_code=_decision_to_http_status(decision),
            detail=decision.to_dict(),
        )
    return decision


def require_feature(
    feature: FeatureId,
    surface: EnforcementSurface = EnforcementSurface.REST,
):
    """
    FastAPI dependency factory: gate a route on a plan feature.

    Returns a Depends-compatible callable that resolves the current user,
    enforces plan entitlements, and either returns an EnforcementDecision
    (access granted) or raises HTTPException (access denied).

    Status codes raised:
        402 — payment / credits required
        403 — feature not in plan
        423 — account locked / abuse-blocked

    Example::

        @router.post("/dictation")
        def dictation(
            _gate: EnforcementDecision = Depends(
                require_feature(FeatureId.VOICE_TRANSCRIPTION)
            ),
            current_user: AuthUser = Depends(get_current_user),
        ):
            user_id = UUID(current_user.user_id)
            ...
    """
    def _gate(current_user: AuthUser = Depends(get_current_user)) -> EnforcementDecision:
        user_id = UUID(current_user.user_id)
        return gate_feature(user_id, feature, surface)

    # Preserve feature label for test introspection and OpenAPI docs
    _gate.__name__ = f"gate_{feature.value}"
    return _gate

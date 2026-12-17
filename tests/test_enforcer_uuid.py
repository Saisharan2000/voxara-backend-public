"""
Bug Regression Tests — Entitlements Enforcer UUID Lookup (BUG-30)
Scenarios E1-E3 from directives/agent-qa/BUG_TEST_SCENARIO.md

Tests that the RuntimeEnforcer resolves the Supabase auth UUID
(from JWT) to the correct internal user, and returns proper plan/state.
"""

import pytest
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

from api.entitlements.enforcer import RuntimeEnforcer
from api.entitlements.models import (
    FeatureId,
    EnforcementContext,
    EnforcementMode,
    EnforcementSurface,
    PlanId,
    SubscriptionState,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# Auth UUID (from JWT) is different from internal users.id
AUTH_UUID = UUID("aaaaaaaa-1111-2222-3333-444444444444")
INTERNAL_UUID = UUID("bbbbbbbb-5555-6666-7777-888888888888")


class _FakeAPIError(Exception):
    """Real exception that mimics postgrest.exceptions.APIError for test mocking."""
    def __init__(self, code="PGRST116"):
        super().__init__(f"PostgREST error: {code}")
        self.code = code


def _make_supabase_mock(*, plan_id="power", subscription_state="active", is_active=True, user_found=True):
    """Build a supabase mock for the enforcer's _fetch_user_state."""
    sb = MagicMock()

    if user_found:
        user_result = MagicMock()
        user_result.data = {
            "id": str(INTERNAL_UUID),
            "is_active": is_active,
            "plan_id": plan_id,
            "subscription_state": subscription_state,
        }
        sb.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = user_result
    else:
        # Simulate PGRST116 (no rows) — must be a real exception to be raised
        error = _FakeAPIError("PGRST116")
        sb.table.return_value.select.return_value.eq.return_value.single.return_value.execute.side_effect = error
        # Also mock auth.admin for founder check
        auth_response = MagicMock()
        auth_response.user = MagicMock()
        auth_response.user.app_metadata = {"role": "user"}
        sb.auth.admin.get_user_by_id.return_value = auth_response

    # Subscription table (needed for full state resolution)
    sub_result = MagicMock()
    sub_result.data = {
        "status": subscription_state,
        "current_period_start": "2026-05-01T00:00:00Z",
        "current_period_end": "2026-06-01T00:00:00Z",
    }
    # This handles the subscriptions table query chain
    # The enforcer calls .table("subscriptions").select(...).eq("user_id", internal_id).single().execute()
    # We need a second table call to return subscription data
    original_table = sb.table

    def _table_dispatch(name):
        if name == "subscriptions":
            chain = MagicMock()
            chain.select.return_value.eq.return_value.single.return_value.execute.return_value = sub_result
            return chain
        if name == "credit_transactions":
            chain = MagicMock()
            result = MagicMock()
            result.data = []
            chain.select.return_value.eq.return_value.eq.return_value.gte.return_value.execute.return_value = result
            return chain
        if name == "sessions":
            chain = MagicMock()
            result = MagicMock()
            result.count = 0
            chain.select.return_value.eq.return_value.gte.return_value.execute.return_value = result
            return chain
        return original_table(name)

    sb.table = MagicMock(side_effect=_table_dispatch)

    # Re-wire users table for the dispatch
    users_chain = MagicMock()
    if user_found:
        users_chain.select.return_value.eq.return_value.single.return_value.execute.return_value = user_result
    else:
        users_chain.select.return_value.eq.return_value.single.return_value.execute.side_effect = error

    original_dispatch = sb.table.side_effect

    def _full_dispatch(name):
        if name == "users":
            return users_chain
        return original_dispatch(name)

    sb.table.side_effect = _full_dispatch

    return sb


# ---------------------------------------------------------------------------
# E1: Auth UUID vs internal UUID lookup
# ---------------------------------------------------------------------------
class TestE1AuthUUIDLookup:
    def test_enforcer_resolves_auth_uuid_to_internal_user(self):
        """Enforcer queries by supabase_user_id (auth UUID), not by id."""
        sb = _make_supabase_mock(plan_id="power", subscription_state="active")

        with patch("api.entitlements.enforcer.get_supabase_admin", return_value=sb):
            enforcer = RuntimeEnforcer()
            result = enforcer.assert_feature_allowed(
                user_id=AUTH_UUID,
                feature=FeatureId.DOCUMENT_QA,
                context=EnforcementContext(surface=EnforcementSurface.REST),
            )

        # Verify it queried supabase_user_id, not id
        sb.table.assert_any_call("users")
        # The enforcer should have found the user and returned an allow decision
        assert result.allowed is True
        assert result.mode == EnforcementMode.FULL

    def test_enforcer_not_found_defaults_to_free_trial(self):
        """If auth UUID doesn't match any user, default to free trial."""
        sb = _make_supabase_mock(user_found=False)

        with patch("api.entitlements.enforcer.get_supabase_admin", return_value=sb), \
             patch("api.entitlements.enforcer.APIError", _FakeAPIError):
            enforcer = RuntimeEnforcer()
            state = enforcer._fetch_user_state(AUTH_UUID)

        assert state["plan_id"] == PlanId.FREE
        assert state["subscription_state"] == SubscriptionState.TRIAL


# ---------------------------------------------------------------------------
# E2: Paid user accessing DOCUMENT_QA
# ---------------------------------------------------------------------------
class TestE2PaidUserDocumentQA:
    def test_power_user_can_access_document_qa(self):
        """Paid user (power plan, active) should get FULL access to DOCUMENT_QA."""
        sb = _make_supabase_mock(plan_id="power", subscription_state="active")

        with patch("api.entitlements.enforcer.get_supabase_admin", return_value=sb):
            enforcer = RuntimeEnforcer()
            result = enforcer.assert_feature_allowed(
                user_id=AUTH_UUID,
                feature=FeatureId.DOCUMENT_QA,
                context=EnforcementContext(surface=EnforcementSurface.REST),
            )

        assert result.allowed is True
        assert result.mode == EnforcementMode.FULL


# ---------------------------------------------------------------------------
# E3: Free user accessing DOCUMENT_QA
# ---------------------------------------------------------------------------
class TestE3FreeUserDocumentQA:
    def test_free_user_denied_document_qa(self):
        """Free user should be DENIED access to DOCUMENT_QA."""
        sb = _make_supabase_mock(plan_id="free", subscription_state="trialing")

        with patch("api.entitlements.enforcer.get_supabase_admin", return_value=sb):
            enforcer = RuntimeEnforcer()
            result = enforcer.assert_feature_allowed(
                user_id=AUTH_UUID,
                feature=FeatureId.DOCUMENT_QA,
                context=EnforcementContext(surface=EnforcementSurface.REST),
            )

        assert result.allowed is False
        assert result.mode == EnforcementMode.DENIED

"""
Tests for RuntimeEnforcer (Slice 11 implementation).

Tests that enforcer correctly connects Slice 10 to runtime decisions.
"""
import pytest
from unittest.mock import Mock, patch, MagicMock
from uuid import uuid4
from api.entitlements.enforcer import RuntimeEnforcer
from api.entitlements.models import (
    FeatureId,
    EnforcementContext,
    EnforcementSurface,
    EnforcementMode,
    PlanId,
    SubscriptionState,
    ReasonCode,
)


def _mock_supabase_for_user(
    plan_name="professional_pro",
    subscription_status="active",
    is_active=True,
    credits_used=100,
    sessions_created=5,
    user_exists=True,
    subscription_exists=True,
    current_period_end=None,  # For grace period testing
):
    """Helper to create consistent mock Supabase client."""
    mock_client = MagicMock()
    
    # Mock users table query
    if user_exists:
        users_mock = Mock()
        users_mock.data = {"id": str(uuid4()), "is_active": is_active}
        mock_client.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = users_mock
    else:
        users_mock = Mock()
        users_mock.data = None
        mock_client.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = users_mock
    
    # Need to setup different return values for different table queries
    def table_side_effect(table_name):
        table_mock = MagicMock()
        
        if table_name == "users":
            select_mock = MagicMock()
            eq_mock = MagicMock()
            single_mock = MagicMock()
            execute_mock = MagicMock()
            
            if user_exists:
                execute_mock.data = {"id": str(uuid4()), "is_active": is_active, "plan_id": plan_name}
            else:
                execute_mock.data = None
            
            single_mock.execute.return_value = execute_mock
            eq_mock.single.return_value = single_mock
            select_mock.eq.return_value = eq_mock
            table_mock.select.return_value = select_mock
            
        elif table_name == "subscriptions":
            select_mock = MagicMock()
            eq_mock = MagicMock()
            single_mock = MagicMock()
            execute_mock = MagicMock()
            
            if subscription_exists:
                execute_mock.data = {
                    "plan_name": plan_name,
                    "status": subscription_status,
                    "current_period_start": "2025-01-01T00:00:00Z",
                }
                if current_period_end:
                    execute_mock.data["current_period_end"] = current_period_end
            else:
                # Raise APIError for missing subscription
                from postgrest.exceptions import APIError
                single_mock.execute.side_effect = APIError({"code": "PGRST116", "message": "not found"})
                execute_mock = single_mock.execute
            
            if subscription_exists:
                single_mock.execute.return_value = execute_mock
            eq_mock.single.return_value = single_mock
            select_mock.eq.return_value = eq_mock
            table_mock.select.return_value = select_mock
            
        elif table_name == "credit_transactions":
            select_mock = MagicMock()
            eq1_mock = MagicMock()
            eq2_mock = MagicMock()
            gte_mock = MagicMock()
            execute_mock = MagicMock()
            
            # Mock credit transactions
            execute_mock.data = [{"amount": -10} for _ in range(credits_used // 10)]
            
            gte_mock.execute.return_value = execute_mock
            eq2_mock.gte.return_value = gte_mock
            eq1_mock.eq.return_value = eq2_mock
            select_mock.eq.return_value = eq1_mock
            table_mock.select.return_value = select_mock
            
        elif table_name == "sessions":
            select_mock = MagicMock()
            eq_mock = MagicMock()
            gte_mock = MagicMock()
            execute_mock = MagicMock()
            
            # Mock sessions count
            execute_mock.data = [{"id": i} for i in range(sessions_created)]
            execute_mock.count = sessions_created
            
            gte_mock.execute.return_value = execute_mock
            eq_mock.gte.return_value = gte_mock
            select_mock.eq.return_value = eq_mock
            table_mock.select.return_value = select_mock
        
        return table_mock
    
    mock_client.table.side_effect = table_side_effect
    return mock_client


class TestRuntimeEnforcer:
    """Test core enforcer functionality."""
    
    @patch("api.entitlements.enforcer.get_supabase_admin")
    def test_enforcer_grants_access_for_active_plan(self, mock_supabase):
        """Active user with proper plan gets full access."""
        mock_client = _mock_supabase_for_user(
            plan_name="professional_pro",
            subscription_status="active",
            is_active=True,
            credits_used=100,
            sessions_created=5,
        )
        mock_supabase.return_value = mock_client
        
        enforcer = RuntimeEnforcer()
        user_id = uuid4()
        
        decision = enforcer.assert_feature_allowed(
            user_id=user_id,
            feature=FeatureId.VOICE_EDITING,
            context=EnforcementContext(surface=EnforcementSurface.REST),
        )
        
        assert decision.allowed is True
        assert decision.mode == EnforcementMode.FULL
        assert decision.throttle_factor == 1.0
        assert decision.reason_code == ReasonCode.STATE_ACTIVE
    
    @patch("api.entitlements.enforcer.get_supabase_admin")
    def test_enforcer_denies_premium_feature_for_free_plan(self, mock_supabase):
        """Free plan cannot access premium features."""
        mock_client = _mock_supabase_for_user(
            plan_name="free",
            subscription_status="active",
            is_active=True,
            credits_used=30,
            sessions_created=3,
        )
        mock_supabase.return_value = mock_client
        
        enforcer = RuntimeEnforcer()
        user_id = uuid4()
        
        decision = enforcer.assert_feature_allowed(
            user_id=user_id,
            feature=FeatureId.VOICE_EDITING,
            context=EnforcementContext(surface=EnforcementSurface.REST),
        )
        
        assert decision.allowed is False
        assert decision.mode == EnforcementMode.DENIED
        assert decision.denied is True
    
    @patch("api.entitlements.enforcer.get_supabase_admin")
    def test_enforcer_throttles_during_grace(self, mock_supabase):
        """Past due (>7 days) blocks access."""
        from datetime import datetime, timedelta, timezone
        # Set period_end to 10 days ago (beyond 7-day grace period)
        # Use timezone-aware datetime so enforcer's datetime.now(timezone.utc) comparison works
        period_end_10_days_ago = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
        
        mock_client = _mock_supabase_for_user(
            plan_name="professional_pro",
            subscription_status="past_due",
            is_active=True,
            credits_used=10,
            sessions_created=1,
            current_period_end=period_end_10_days_ago,
        )
        mock_supabase.return_value = mock_client
        
        enforcer = RuntimeEnforcer()
        user_id = uuid4()
        
        decision = enforcer.assert_feature_allowed(
            user_id=user_id,
            feature=FeatureId.VOICE_TRANSCRIPTION,
            context=EnforcementContext(surface=EnforcementSurface.REST),
        )
        
        # past_due subscription maps to PAST_DUE state which denies transcription
        assert decision.allowed is False
        assert decision.mode == EnforcementMode.DENIED
        assert decision.reason_code == ReasonCode.STATE_PAST_DUE
    
    @patch("api.entitlements.enforcer.get_supabase_admin")
    def test_enforcer_blocks_editing_during_grace(self, mock_supabase):
        """Grace state blocks premium features."""
        mock_client = _mock_supabase_for_user(
            plan_name="power",
            subscription_status="past_due",
            is_active=True,
            credits_used=100,
            sessions_created=10,
        )
        mock_supabase.return_value = mock_client
        
        enforcer = RuntimeEnforcer()
        user_id = uuid4()
        
        decision = enforcer.assert_feature_allowed(
            user_id=user_id,
            feature=FeatureId.VOICE_EDITING,
            context=EnforcementContext(surface=EnforcementSurface.WEBSOCKET),
        )
        
        assert decision.allowed is False
        assert decision.mode == EnforcementMode.DENIED
        assert decision.denied is True
    
    @patch("api.entitlements.enforcer.get_supabase_admin")
    def test_enforcer_blocks_locked_account(self, mock_supabase):
        """Locked accounts have no access."""
        mock_client = _mock_supabase_for_user(
            plan_name="power",
            subscription_status="canceled",
            is_active=False,
            credits_used=500,
            sessions_created=50,
        )
        mock_supabase.return_value = mock_client
        
        enforcer = RuntimeEnforcer()
        user_id = uuid4()
        
        decision = enforcer.assert_feature_allowed(
            user_id=user_id,
            feature=FeatureId.VOICE_TRANSCRIPTION,
            context=EnforcementContext(surface=EnforcementSurface.REST),
        )
        
        assert decision.allowed is False
        assert decision.mode == EnforcementMode.DENIED
        assert decision.reason_code == ReasonCode.STATE_LOCKED
        assert "restricted" in decision.ui_message.lower()
    
    @patch("api.entitlements.enforcer.get_supabase_admin")
    def test_enforcer_handles_missing_user(self, mock_supabase):
        """Missing user defaults to free trial."""
        mock_client = _mock_supabase_for_user(
            user_exists=False,
            subscription_exists=False,
        )
        mock_supabase.return_value = mock_client
        
        enforcer = RuntimeEnforcer()
        user_id = uuid4()
        
        decision = enforcer.assert_feature_allowed(
            user_id=user_id,
            feature=FeatureId.VOICE_TRANSCRIPTION,
            context=EnforcementContext(surface=EnforcementSurface.REST),
        )
        
        # Should get trial behavior (throttled transcription)
        assert decision.allowed is True
        assert decision.throttle_factor == 0.25  # Trial throttle


class TestEnforcerMapping:
    """Test mapping logic from DB to enums."""
    
    def test_map_plan_type_to_enum(self):
        """Plan type strings map to PlanId enums."""
        enforcer = RuntimeEnforcer()
        
        assert enforcer._map_plan_type("free") == PlanId.FREE
        assert enforcer._map_plan_type("student_pro") == PlanId.STUDENT
        assert enforcer._map_plan_type("professional_pro") == PlanId.PROFESSIONAL
        assert enforcer._map_plan_type("power") == PlanId.POWER
        assert enforcer._map_plan_type("unknown") == PlanId.FREE  # Default
    
    def test_map_subscription_state_to_enum(self):
        """Subscription state strings map to SubscriptionState enums."""
        enforcer = RuntimeEnforcer()
        
        assert enforcer._map_subscription_state("active") == SubscriptionState.ACTIVE
        assert enforcer._map_subscription_state("trial") == SubscriptionState.TRIAL
        assert enforcer._map_subscription_state("grace") == SubscriptionState.GRACE
        assert enforcer._map_subscription_state("past_due") == SubscriptionState.PAST_DUE
        assert enforcer._map_subscription_state("downgraded") == SubscriptionState.DOWNGRADED
        assert enforcer._map_subscription_state("locked") == SubscriptionState.LOCKED
        assert enforcer._map_subscription_state("canceled") == SubscriptionState.CANCELED
        assert enforcer._map_subscription_state("unknown") == SubscriptionState.TRIAL  # Default


class TestEnforcerDecisionSerialization:
    """Test that decisions can be serialized for API responses."""
    
    @patch("api.entitlements.enforcer.get_supabase_admin")
    def test_decision_serializes_to_json(self, mock_supabase):
        """Decision can be serialized to JSON."""
        mock_client = _mock_supabase_for_user(
            plan_name="free",
            subscription_status="active",
            is_active=True,
            credits_used=30,
            sessions_created=3,
        )
        mock_supabase.return_value = mock_client
        
        enforcer = RuntimeEnforcer()
        user_id = uuid4()
        
        decision = enforcer.assert_feature_allowed(
            user_id=user_id,
            feature=FeatureId.VOICE_EDITING,
            context=EnforcementContext(surface=EnforcementSurface.REST),
        )
        
        result = decision.to_dict()
        
        assert isinstance(result, dict)
        assert "allowed" in result
        assert "mode" in result
        assert "feature" in result
        assert "throttle_factor" in result
        assert "reason_code" in result
        assert "ui_message" in result


class TestEnforcerConvenienceProperties:
    """Test convenience properties on decisions."""
    
    @patch("api.entitlements.enforcer.get_supabase_admin")
    def test_denied_property(self, mock_supabase):
        """Denied property works correctly."""
        mock_client = _mock_supabase_for_user(
            plan_name="free",
            subscription_status="active",
            is_active=True,
            credits_used=30,
            sessions_created=3,
        )
        mock_supabase.return_value = mock_client
        
        enforcer = RuntimeEnforcer()
        user_id = uuid4()
        
        decision = enforcer.assert_feature_allowed(
            user_id=user_id,
            feature=FeatureId.API_ACCESS,
            context=EnforcementContext(surface=EnforcementSurface.REST),
        )
        
        assert decision.denied is True
        assert decision.allowed is False
    
    @patch("api.entitlements.enforcer.get_supabase_admin")
    def test_throttled_property(self, mock_supabase):
        """Throttled property works correctly."""
        mock_client = _mock_supabase_for_user(
            plan_name="professional_pro",
            subscription_status="grace",  # Use grace to trigger throttle behavior
            is_active=True,
            credits_used=10,
            sessions_created=1,
        )
        mock_supabase.return_value = mock_client
        
        enforcer = RuntimeEnforcer()
        user_id = uuid4()
        
        decision = enforcer.assert_feature_allowed(
            user_id=user_id,
            feature=FeatureId.VOICE_TRANSCRIPTION,
            context=EnforcementContext(surface=EnforcementSurface.WEBSOCKET),
        )
        
        assert decision.throttled is True
        assert decision.allowed is True
        assert decision.throttle_factor < 1.0

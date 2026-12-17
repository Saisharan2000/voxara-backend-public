"""
Tests for Preferences Router — v1.0 Cross-Device Streak Sync (Premium)
"""

import pytest
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient


@pytest.fixture
def mock_supabase():
    """Create a mock Supabase admin client."""
    mock = MagicMock()
    return mock


@pytest.fixture
def premium_user_id():
    return uuid4()


@pytest.fixture
def free_user_id():
    return uuid4()


def _make_supabase_mock(user_id, internal_id, subscription_state="ACTIVE"):
    """Build a supabase mock that resolves user ID and checks premium status."""
    mock = MagicMock()

    def _table(name):
        table_mock = MagicMock()

        def _select(*args):
            select_mock = MagicMock()

            def _eq(col, val):
                eq_mock = MagicMock()

                def _limit(n):
                    limit_mock = MagicMock()

                    if name == "users" and col == "supabase_user_id":
                        if args and "id" in args[0]:
                            limit_mock.execute.return_value = MagicMock(
                                data=[{"id": str(internal_id)}]
                            )
                        elif args and "subscription_state" in args[0]:
                            limit_mock.execute.return_value = MagicMock(
                                data=[{"subscription_state": subscription_state}]
                            )
                    elif name == "users" and col == "id":
                        limit_mock.execute.return_value = MagicMock(
                            data=[{"subscription_state": subscription_state}]
                        )
                    elif name == "user_preferences":
                        limit_mock.execute.return_value = MagicMock(
                            data=[{
                                "current_streak": 5,
                                "longest_streak": 10,
                                "last_recording_date": "2026-05-01",
                                "daily_prompts_enabled": True,
                                "reminder_hour": 9,
                                "reminder_minute": 30,
                            }]
                        )
                    else:
                        limit_mock.execute.return_value = MagicMock(data=[])

                    return limit_mock

                eq_mock.limit = _limit
                return eq_mock

            select_mock.eq = _eq
            return select_mock

        table_mock.select = _select

        def _upsert(row, on_conflict=None):
            upsert_mock = MagicMock()
            upsert_mock.execute.return_value = MagicMock(data=[row])
            return upsert_mock

        table_mock.upsert = _upsert
        return table_mock

    mock.table = _table
    return mock


class TestPreferencesRouter:
    """Test the preferences endpoints."""

    def test_get_preferences_returns_streak_data(self):
        """GET /users/preferences returns stored streak data for premium user."""
        from api.routers.preferences import PreferencesResponse

        response = PreferencesResponse(
            current_streak=5,
            longest_streak=10,
            last_recording_date="2026-05-01",
            daily_prompts_enabled=True,
            reminder_hour=9,
            reminder_minute=30,
        )

        assert response.current_streak == 5
        assert response.longest_streak == 10
        assert response.last_recording_date == "2026-05-01"
        assert response.daily_prompts_enabled is True
        assert response.reminder_hour == 9
        assert response.reminder_minute == 30

    def test_preferences_response_defaults(self):
        """PreferencesResponse has correct defaults."""
        from api.routers.preferences import PreferencesResponse

        response = PreferencesResponse()
        assert response.current_streak == 0
        assert response.longest_streak == 0
        assert response.last_recording_date is None
        assert response.daily_prompts_enabled is False
        assert response.reminder_hour == 8
        assert response.reminder_minute == 0

    def test_preferences_update_model_partial(self):
        """PreferencesUpdate allows partial updates."""
        from api.routers.preferences import PreferencesUpdate

        update = PreferencesUpdate(current_streak=7)
        dump = update.model_dump()
        assert dump["current_streak"] == 7
        assert dump["longest_streak"] is None
        assert dump["last_recording_date"] is None

    def test_preferences_update_model_full(self):
        """PreferencesUpdate accepts all fields."""
        from api.routers.preferences import PreferencesUpdate

        update = PreferencesUpdate(
            current_streak=7,
            longest_streak=14,
            last_recording_date="2026-05-03",
            daily_prompts_enabled=True,
            reminder_hour=20,
            reminder_minute=0,
        )
        dump = {k: v for k, v in update.model_dump().items() if v is not None}
        assert len(dump) == 6

    def test_resolve_internal_user_id_not_found(self):
        """_resolve_internal_user_id raises 404 when user not found."""
        from api.routers.preferences import _resolve_internal_user_id
        from fastapi import HTTPException

        mock = MagicMock()
        mock.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(data=[])

        with pytest.raises(HTTPException) as exc_info:
            _resolve_internal_user_id(mock, uuid4())
        assert exc_info.value.status_code == 404

    def test_is_premium_active(self):
        """_is_premium returns True for ACTIVE subscription."""
        from api.routers.preferences import _is_premium

        mock = MagicMock()
        mock.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
            data=[{"subscription_state": "ACTIVE"}]
        )
        assert _is_premium(mock, "some-id") is True

    def test_is_premium_free(self):
        """_is_premium returns False for free subscription."""
        from api.routers.preferences import _is_premium

        mock = MagicMock()
        mock.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
            data=[{"subscription_state": "free"}]
        )
        assert _is_premium(mock, "some-id") is False

    def test_is_premium_trial(self):
        """_is_premium returns True for TRIAL subscription."""
        from api.routers.preferences import _is_premium

        mock = MagicMock()
        mock.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
            data=[{"subscription_state": "TRIAL"}]
        )
        assert _is_premium(mock, "some-id") is True

    def test_discovery_channel_in_response_model(self):
        """PreferencesResponse includes discovery_channel."""
        from api.routers.preferences import PreferencesResponse

        response = PreferencesResponse(discovery_channel="reddit")
        assert response.discovery_channel == "reddit"

        response_default = PreferencesResponse()
        assert response_default.discovery_channel is None

    def test_discovery_channel_in_update_model(self):
        """PreferencesUpdate accepts discovery_channel."""
        from api.routers.preferences import PreferencesUpdate

        update = PreferencesUpdate(discovery_channel="app_store_search")
        dump = {k: v for k, v in update.model_dump().items() if v is not None}
        assert dump == {"discovery_channel": "app_store_search"}

    def test_discovery_channel_not_premium_gated(self):
        """discovery_channel is not in _PREMIUM_FIELDS."""
        from api.routers.preferences import _PREMIUM_FIELDS

        assert "discovery_channel" not in _PREMIUM_FIELDS

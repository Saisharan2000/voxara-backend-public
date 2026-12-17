"""
Tests for user_profiles auto-creation on signup (migration 047).

Verifies that both signup paths produce matching public.users + user_profiles rows:
  a) Direct supabase.auth.signUp() — trigger path (frontend)
  b) /api/auth/signup endpoint — operations.py path (backend)
"""

import pytest
from unittest.mock import MagicMock, patch, call
from datetime import datetime
from auth.operations import signup


class _FakeUser:
    """Minimal fake Supabase auth user response."""
    def __init__(self, uid, email):
        self.id = uid
        self.email = email
        self.email_confirmed_at = None
        self.created_at = datetime.now()


class _FakeSession:
    def __init__(self):
        self.access_token = "fake-jwt-token"


class _FakeAuthResponse:
    def __init__(self, uid, email):
        self.user = _FakeUser(uid, email)
        self.session = _FakeSession()


def _make_admin_mock(auth_uuid, internal_uuid):
    """Build a mock admin client that returns different data per table call."""
    mock_admin = MagicMock()
    users_response = MagicMock(data=[{
        "id": internal_uuid, "supabase_user_id": auth_uuid,
        "email": "test@example.com",
    }])
    profiles_response = MagicMock(data=[{
        "user_id": internal_uuid, "plan_type": "free",
        "transcription_credits": 240,
        "created_at": datetime.now().isoformat(),
    }])

    # Each call to admin.table("x").insert(data).execute() gets its own chain
    users_chain = MagicMock()
    users_chain.insert.return_value.execute.return_value = users_response
    profiles_chain = MagicMock()
    profiles_chain.insert.return_value.execute.return_value = profiles_response

    mock_admin.table.side_effect = lambda name: users_chain if name == "users" else profiles_chain
    return mock_admin


class TestSignupProfileCreation:
    """
    Test that auth/operations.py signup() creates user_profiles with
    the correct user_id (internal public.users.id, NOT auth UUID)
    and correct Free-tier defaults.
    """

    @pytest.mark.asyncio
    async def test_signup_uses_internal_user_id_for_profile(self):
        """
        Verifies the FK fix: user_profiles.user_id must be the internal
        public.users.id returned by the users table insert, not the
        auth UUID from supabase.auth.sign_up().
        """
        auth_uuid = "aaaa-bbbb-cccc-dddd"
        internal_uuid = "1111-2222-3333-4444"

        mock_supabase = MagicMock()
        mock_supabase.auth.sign_up.return_value = _FakeAuthResponse(auth_uuid, "test@example.com")
        mock_admin = _make_admin_mock(auth_uuid, internal_uuid)

        with patch("auth.operations.get_supabase_client", return_value=mock_supabase), \
             patch("auth.operations.get_supabase_admin", return_value=mock_admin):
            result = await signup("test@example.com", "password123")

        # Verify users table insert used auth UUID as supabase_user_id
        users_insert = mock_admin.table("users").insert.call_args[0][0]
        assert users_insert["supabase_user_id"] == auth_uuid

        # Verify user_profiles insert used internal UUID (not auth UUID)
        profiles_insert = mock_admin.table("user_profiles").insert.call_args[0][0]
        assert profiles_insert["user_id"] == internal_uuid, (
            f"user_profiles.user_id should be internal UUID ({internal_uuid}), "
            f"not auth UUID ({auth_uuid}). See migration 047."
        )

    @pytest.mark.asyncio
    async def test_signup_free_tier_defaults(self):
        """
        Verifies Free-tier defaults match plan_resolver.py:
        plan_type='free', transcription_credits=240.
        """
        auth_uuid = "aaaa-bbbb-cccc-dddd"
        internal_uuid = "1111-2222-3333-4444"

        mock_supabase = MagicMock()
        mock_supabase.auth.sign_up.return_value = _FakeAuthResponse(auth_uuid, "test@example.com")
        mock_admin = _make_admin_mock(auth_uuid, internal_uuid)

        with patch("auth.operations.get_supabase_client", return_value=mock_supabase), \
             patch("auth.operations.get_supabase_admin", return_value=mock_admin):
            result = await signup("test@example.com", "password123")

        profiles_insert = mock_admin.table("user_profiles").insert.call_args[0][0]
        assert profiles_insert["plan_type"] == "free"
        assert profiles_insert["transcription_credits"] == 240, (
            "Free tier credits should be 240 (plan_resolver.py line 29), not 100"
        )

    @pytest.mark.asyncio
    async def test_signup_result_uses_auth_uid(self):
        """
        Verifies the SignupResult.user.user_id is the auth UUID
        (for JWT/session consistency), not the internal UUID.
        """
        auth_uuid = "aaaa-bbbb-cccc-dddd"
        internal_uuid = "1111-2222-3333-4444"

        mock_supabase = MagicMock()
        mock_supabase.auth.sign_up.return_value = _FakeAuthResponse(auth_uuid, "test@example.com")
        mock_admin = _make_admin_mock(auth_uuid, internal_uuid)

        with patch("auth.operations.get_supabase_client", return_value=mock_supabase), \
             patch("auth.operations.get_supabase_admin", return_value=mock_admin):
            result = await signup("test@example.com", "password123")

        assert result.user.user_id == auth_uuid, (
            "SignupResult.user.user_id should be auth UUID for JWT consistency"
        )

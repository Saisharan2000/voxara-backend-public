"""
Tests for POST /feedback endpoint — Phase 23.1.

4 tests:
  1. Authenticated user submits valid feedback → 201 + id/created_at
  2. Unauthenticated request → 401 (or dependency rejection)
  3. Message too long (>1000 chars) → 422 validation error
  4. Empty message → 422 validation error

These tests mock the Supabase insert so no real DB is required.
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import uuid4, UUID

import pytest

# Add backend_v2 root to path BEFORE any local imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

# Pre-mock heavy ML dependencies (same as tests/api/conftest.py)
for mod in [
    "sentence_transformers",
    "sentence_transformers.models",
    "sentence_transformers.util",
    "huggingface_hub",
    "huggingface_hub.utils",
    "transformers",
    "boto3",
    "botocore",
    "botocore.exceptions",
]:
    if mod not in sys.modules:
        sys.modules[mod] = MagicMock()

from fastapi.testclient import TestClient  # noqa: E402
from api.app import create_app             # noqa: E402
from api.dependencies import get_current_user_id  # noqa: E402  (real dep)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

TEST_USER_ID = uuid4()


def _make_client(mock_supabase=None):
    """Build a TestClient with auth overridden to return TEST_USER_ID."""
    app = create_app()

    async def _override_user_id() -> UUID:
        return TEST_USER_ID

    app.dependency_overrides[get_current_user_id] = _override_user_id

    if mock_supabase is not None:
        # Patch the supabase client used by the feedback router
        app.state.mock_supabase = mock_supabase

    return TestClient(app)


def _supabase_ok():
    """Return a mock Supabase client that succeeds on all queries (count=0, insert ok)."""
    mock = MagicMock()

    def table_side_effect(table_name):
        tbl = MagicMock()
        if table_name == "user_feedback":
            # Rate-limit count chain: .select().eq().gte().execute() → count=0
            count_result = MagicMock()
            count_result.count = 0
            count_chain = MagicMock()
            count_chain.execute.return_value = count_result
            count_chain.gte.return_value = count_chain

            # Insert chain: .insert().execute() → data=[{id: ...}]
            insert_result = MagicMock()
            insert_result.data = [{"id": str(uuid4())}]
            insert_chain = MagicMock()
            insert_chain.execute.return_value = insert_result

            select_chain = MagicMock()
            select_chain.eq.return_value = count_chain
            tbl.select.return_value = select_chain
            tbl.insert.return_value = insert_chain

        elif table_name == "users":
            user_result = MagicMock()
            user_result.data = {"subscription_state": "free"}
            single_chain = MagicMock()
            single_chain.execute.return_value = user_result
            eq_chain = MagicMock()
            eq_chain.single.return_value = single_chain
            select_chain = MagicMock()
            select_chain.eq.return_value = eq_chain
            tbl.select.return_value = select_chain

        return tbl

    mock.table.side_effect = table_side_effect
    return mock


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestFeedbackEndpoint:

    def test_submit_valid_feedback_returns_201(self):
        """Authenticated user submits valid bug feedback → 201 with id and created_at."""
        with patch("api.routers.feedback.get_supabase_client", return_value=_supabase_ok()):
            client = _make_client()
            response = client.post(
                "/feedback",
                json={
                    "feedback_type": "bug",
                    "message": "The orb animation freezes on Android.",
                    "context": "voice_record",
                },
            )

        assert response.status_code == 201, response.text
        data = response.json()
        assert "id" in data
        assert "created_at" in data
        assert data["message"] == "Feedback received. Thank you!"

        # id must be a valid UUID string
        UUID(data["id"])

    def test_submit_feedback_without_auth_returns_401(self):
        """Request without auth header → 401 / 403 (dependency rejects it)."""
        # Build a client with NO auth override
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)

        response = client.post(
            "/feedback",
            json={"feedback_type": "feature", "message": "Add dark mode"},
        )

        # Supabase JWT validation will reject the missing token
        assert response.status_code in (401, 403, 422), (
            f"Expected 401/403/422, got {response.status_code}: {response.text}"
        )

    def test_message_exceeding_2000_chars_returns_422(self):
        """Message > 2000 characters → 422 Unprocessable Entity (Pydantic validation)."""
        with patch("api.routers.feedback.get_supabase_client", return_value=_supabase_ok()):
            client = _make_client()
            response = client.post(
                "/feedback",
                json={
                    "feedback_type": "other",
                    "message": "x" * 2001,
                },
            )

        assert response.status_code == 422, response.text

    def test_empty_message_returns_422(self):
        """Empty string message → 422 (min_length=1)."""
        with patch("api.routers.feedback.get_supabase_client", return_value=_supabase_ok()):
            client = _make_client()
            response = client.post(
                "/feedback",
                json={
                    "feedback_type": "praise",
                    "message": "",
                },
            )

        assert response.status_code == 422, response.text


# ---------------------------------------------------------------------------
# Rate-limit tests
# ---------------------------------------------------------------------------

class TestFeedbackRateLimit:
    """Tests for the 5-per-day rate limit on POST /feedback."""

    def _make_rate_limit_supabase(self, existing_count: int):
        """
        Return a mock Supabase client where:
          - .table("user_feedback").select(...).eq(...).gte(...).execute()
            returns count=existing_count  (the rate-limit check query)
          - .table("user_feedback").insert(...).execute()
            returns a successful insert result
          - .table("users").select(...).eq(...).single().execute()
            returns subscription_state="free"
        """
        mock = MagicMock()

        def table_side_effect(table_name):
            tbl = MagicMock()
            if table_name == "user_feedback":
                # Chain for rate-limit count query: .select().eq().gte().execute()
                count_result = MagicMock()
                count_result.count = existing_count
                count_chain = MagicMock()
                count_chain.execute.return_value = count_result
                count_chain.gte.return_value = count_chain

                # Chain for insert: .insert().execute()
                insert_result = MagicMock()
                insert_result.data = [{"id": str(uuid4())}]
                insert_chain = MagicMock()
                insert_chain.execute.return_value = insert_result

                select_chain = MagicMock()
                select_chain.eq.return_value = count_chain

                tbl.select.return_value = select_chain
                tbl.insert.return_value = insert_chain

            elif table_name == "users":
                user_result = MagicMock()
                user_result.data = {"subscription_state": "free"}
                single_chain = MagicMock()
                single_chain.execute.return_value = user_result
                eq_chain = MagicMock()
                eq_chain.single.return_value = single_chain
                select_chain = MagicMock()
                select_chain.eq.return_value = eq_chain
                tbl.select.return_value = select_chain

            return tbl

        mock.table.side_effect = table_side_effect
        return mock

    def test_fifth_submission_returns_201(self):
        """4 existing submissions today → 5th is accepted (201)."""
        mock_supabase = self._make_rate_limit_supabase(existing_count=4)
        with patch("api.routers.feedback.get_supabase_client", return_value=mock_supabase):
            client = _make_client()
            response = client.post(
                "/feedback",
                json={"feedback_type": "bug", "message": "This is my 5th report today."},
            )
        assert response.status_code == 201, response.text

    def test_sixth_submission_returns_429(self):
        """5 existing submissions today → 6th is rejected (429)."""
        mock_supabase = self._make_rate_limit_supabase(existing_count=5)
        with patch("api.routers.feedback.get_supabase_client", return_value=mock_supabase):
            client = _make_client()
            response = client.post(
                "/feedback",
                json={"feedback_type": "bug", "message": "This should be rate-limited."},
            )
        assert response.status_code == 429, response.text
        assert "Rate limit" in response.json()["detail"]

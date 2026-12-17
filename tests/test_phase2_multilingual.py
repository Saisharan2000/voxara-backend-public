"""
Phase 2 Multilingual — Unit tests for language field, validation, and plan resolution.

Tests:
  - TranscriptCreate schema language field defaults and validation
  - _resolve_plan reads from users table (not subscriptions)
  - STT endpoint language validation
  - SUPPORTED_LANGUAGES consistency between backend modules
"""

import pytest
from pydantic import ValidationError


# ============================================================================
# Schema tests — TranscriptCreate language field
# ============================================================================

_REQUIRED_ENC_FIELDS = dict(
    encrypted_text="dGVzdA==",
    encryption_iv="AAAAAAAAAAAAAAAA",
    encryption_auth_tag="AAAAAAAAAAAAAAAAAAAAAA==",
    encryption_key="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
)


class TestTranscriptCreateLanguage:
    """Verify TranscriptCreate schema accepts and validates the language field."""

    def test_default_language_is_en(self):
        from api.schemas.transcript import TranscriptCreate
        data = TranscriptCreate(**_REQUIRED_ENC_FIELDS)
        assert data.language == "en"

    def test_explicit_language_accepted(self):
        from api.schemas.transcript import TranscriptCreate
        data = TranscriptCreate(**_REQUIRED_ENC_FIELDS, language="es")
        assert data.language == "es"

    def test_all_launch_languages_valid(self):
        from api.schemas.transcript import TranscriptCreate
        for code in ("en", "es", "fr", "pt", "zh", "de", "ja", "it"):
            data = TranscriptCreate(**_REQUIRED_ENC_FIELDS, language=code)
            assert data.language == code

    def test_language_too_short_rejected(self):
        from api.schemas.transcript import TranscriptCreate
        with pytest.raises(ValidationError):
            TranscriptCreate(**_REQUIRED_ENC_FIELDS, language="e")

    def test_language_too_long_rejected(self):
        from api.schemas.transcript import TranscriptCreate
        with pytest.raises(ValidationError):
            TranscriptCreate(**_REQUIRED_ENC_FIELDS, language="toolong")


# ============================================================================
# TranscriptResponse includes language field
# ============================================================================

class TestTranscriptResponseLanguage:
    """Verify TranscriptResponse includes the language field."""

    def _make_response(self, **overrides):
        from api.schemas.transcript import TranscriptResponse
        from uuid import uuid4
        from datetime import datetime, timezone
        defaults = dict(
            id=uuid4(),
            user_id=uuid4(),
            raw_text="test",
            edited_text="test",
            audio_url=None,
            audio_duration_seconds=None,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
            is_deleted=False,
        )
        defaults.update(overrides)
        return TranscriptResponse(**defaults)

    def test_response_has_language(self):
        resp = self._make_response(language="fr")
        assert resp.language == "fr"

    def test_response_language_defaults_en(self):
        resp = self._make_response()
        assert resp.language == "en"


# ============================================================================
# Plan resolution — reads from users table
# ============================================================================

class TestResolvePlan:
    """Verify _resolve_plan reads users.plan_id via supabase_user_id."""

    def test_resolve_plan_reads_users_table(self):
        """_resolve_plan should query users table, not subscriptions."""
        from unittest.mock import MagicMock
        from uuid import uuid4
        from api.routers.usage import _resolve_plan
        from api.entitlements.models import PlanId

        mock_supabase = MagicMock()
        mock_supabase.table.return_value.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = MagicMock(
            data={"plan_id": "student_pro", "subscription_expires_at": "2027-01-01T00:00:00Z"}
        )

        user_id = uuid4()
        plan_id, period_end = _resolve_plan(mock_supabase, user_id)

        # Should query "users" table (not "subscriptions")
        mock_supabase.table.assert_called_with("users")
        # Should use supabase_user_id as key
        mock_supabase.table.return_value.select.return_value.eq.assert_called_with(
            "supabase_user_id", str(user_id)
        )
        assert plan_id == PlanId.STUDENT
        assert period_end == "2027-01-01T00:00:00Z"

    def test_resolve_plan_returns_free_on_missing(self):
        """Missing user → FREE plan."""
        from unittest.mock import MagicMock
        from uuid import uuid4
        from api.routers.usage import _resolve_plan
        from api.entitlements.models import PlanId

        mock_supabase = MagicMock()
        mock_supabase.table.return_value.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = MagicMock(
            data=None
        )

        plan_id, period_end = _resolve_plan(mock_supabase, uuid4())
        assert plan_id == PlanId.FREE
        assert period_end is None


# ============================================================================
# STT endpoint — language set consistency
# ============================================================================

class TestSttLanguageSets:
    """Verify SUPPORTED_LANGUAGES matches across modules."""

    def test_stt_and_transcripts_share_language_set(self):
        from api.routers.stt import SUPPORTED_LANGUAGES as stt_langs
        expected = {"en", "es", "fr", "pt", "zh", "de", "ja", "it"}
        assert stt_langs == expected

    def test_deepgram_map_covers_all_supported(self):
        from api.routers.stt import SUPPORTED_LANGUAGES, DEEPGRAM_LANGUAGE_MAP
        for lang in SUPPORTED_LANGUAGES:
            assert lang in DEEPGRAM_LANGUAGE_MAP, f"{lang} missing from DEEPGRAM_LANGUAGE_MAP"

    def test_enhance_deepgram_map_covers_supported(self):
        from api.routers.transcripts import DEEPGRAM_LANGUAGE_MAP
        for lang in ("en", "es", "fr", "pt", "zh", "de", "ja", "it"):
            assert lang in DEEPGRAM_LANGUAGE_MAP, f"{lang} missing from enhance DEEPGRAM_LANGUAGE_MAP"

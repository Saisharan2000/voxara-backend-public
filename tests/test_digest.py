"""
Tests for Daily Knowledge Digest — P1-A1-017
"""

import pytest
from unittest.mock import MagicMock, patch, AsyncMock
from datetime import datetime, timezone, timedelta


class TestDigestPreferencesModels:
    """Test the Pydantic models for digest preferences."""

    def test_digest_response_defaults(self):
        from api.routers.notifications import DigestPreferencesResponse

        response = DigestPreferencesResponse()
        assert response.enabled is True
        assert response.preferred_time == "09:00"
        assert response.timezone == "UTC"
        assert response.last_sent_at is None

    def test_digest_response_custom(self):
        from api.routers.notifications import DigestPreferencesResponse

        response = DigestPreferencesResponse(
            enabled=False,
            preferred_time="20:00",
            timezone="America/New_York",
            last_sent_at="2026-05-19T09:00:00+00:00",
        )
        assert response.enabled is False
        assert response.preferred_time == "20:00"
        assert response.timezone == "America/New_York"

    def test_digest_update_partial(self):
        from api.routers.notifications import DigestPreferencesUpdate

        update = DigestPreferencesUpdate(enabled=False)
        dump = {k: v for k, v in update.model_dump().items() if v is not None}
        assert dump == {"enabled": False}

    def test_digest_update_full(self):
        from api.routers.notifications import DigestPreferencesUpdate

        update = DigestPreferencesUpdate(
            enabled=True, preferred_time="08:30", timezone="Asia/Kolkata"
        )
        dump = {k: v for k, v in update.model_dump().items() if v is not None}
        assert len(dump) == 3


class TestIsDue:
    """Test the _is_due logic in digest_generator."""

    def test_due_at_preferred_time(self):
        from core.jobs.digest_generator import _is_due

        now = datetime.now(timezone.utc)
        # Align to current 15-min cron window so test isn't minute-sensitive
        window_start = (now.minute // 15) * 15
        preferred = f"{now.hour:02d}:{window_start:02d}"
        assert _is_due(preferred, "UTC", None) is True

    def test_not_due_wrong_hour(self):
        from core.jobs.digest_generator import _is_due

        now = datetime.now(timezone.utc)
        wrong_hour = (now.hour + 6) % 24
        preferred = f"{wrong_hour:02d}:00"
        assert _is_due(preferred, "UTC", None) is False

    def test_not_due_already_sent_today(self):
        from core.jobs.digest_generator import _is_due

        now = datetime.now(timezone.utc)
        window_start = (now.minute // 15) * 15
        preferred = f"{now.hour:02d}:{window_start:02d}"
        last_sent = now.isoformat()
        assert _is_due(preferred, "UTC", last_sent) is False

    def test_due_sent_yesterday(self):
        from core.jobs.digest_generator import _is_due

        now = datetime.now(timezone.utc)
        window_start = (now.minute // 15) * 15
        preferred = f"{now.hour:02d}:{window_start:02d}"
        yesterday = (now - timedelta(days=1)).isoformat()
        assert _is_due(preferred, "UTC", yesterday) is True

    def test_invalid_timezone_falls_back_to_utc(self):
        from core.jobs.digest_generator import _is_due

        now = datetime.now(timezone.utc)
        window_start = (now.minute // 15) * 15
        preferred = f"{now.hour:02d}:{window_start:02d}"
        # Should not raise, falls back to UTC
        result = _is_due(preferred, "Invalid/Timezone", None)
        assert isinstance(result, bool)


class TestGetKnowledgeCount:
    """Test the knowledge node count helper."""

    def test_returns_count(self):
        from core.jobs.digest_generator import _get_knowledge_count

        mock = MagicMock()
        mock.table.return_value.select.return_value.eq.return_value.gte.return_value.execute.return_value = MagicMock(
            count=5
        )
        assert _get_knowledge_count(mock, "user-123") == 5

    def test_returns_zero_when_none(self):
        from core.jobs.digest_generator import _get_knowledge_count

        mock = MagicMock()
        mock.table.return_value.select.return_value.eq.return_value.gte.return_value.execute.return_value = MagicMock(
            count=None
        )
        assert _get_knowledge_count(mock, "user-123") == 0

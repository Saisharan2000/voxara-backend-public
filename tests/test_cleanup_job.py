"""
Path B Stage 6 — Tests for cleanup_failed_enhance_audio job.

Verifies that the hourly cleanup job correctly:
- Identifies records with cleanup_scheduled_at past due
- Deletes audio from S3 and clears DB fields on success
- Leaves records unchanged on S3 failure for retry
- Handles empty result set gracefully
- Handles large batches without issues
- Cleans up records regardless of enhancement_status
"""

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch, call
from uuid import uuid4

import pytest


# ============================================================================
# FIXTURES
# ============================================================================

@pytest.fixture
def mock_supabase():
    """Mock get_supabase_client for the cleanup job."""
    with patch("core.jobs.cleanup_enhance_audio.get_supabase_client") as mock_get:
        mock_client = MagicMock()
        mock_get.return_value = mock_client
        yield mock_client


@pytest.fixture
def mock_s3():
    """Mock S3Service for the cleanup job."""
    with patch("core.jobs.cleanup_enhance_audio.S3Service") as mock_cls:
        mock_instance = MagicMock()
        mock_instance.delete_file.return_value = True
        mock_cls.return_value = mock_instance
        yield mock_instance


def _make_past_due_records(count=1, enhancement_status="complete"):
    """Generate past-due transcript records for testing."""
    records = []
    past_time = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
    for i in range(count):
        tid = str(uuid4())
        records.append({
            "id": tid,
            "audio_url": f"temp/user123/upload{i}/enhance.wav",
            "cleanup_scheduled_at": past_time,
            "enhancement_status": enhancement_status,
        })
    return records


def _setup_query_result(mock_supabase, records):
    """Configure mock for the cleanup query chain."""
    result = MagicMock()
    result.data = records
    mock_supabase.table.return_value \
        .select.return_value \
        .lt.return_value \
        .not_.is_.return_value \
        .limit.return_value \
        .execute.return_value = result
    return result


# ============================================================================
# TESTS
# ============================================================================

class TestCleanupFailedEnhanceAudio:

    def test_no_past_due_records(self, mock_supabase, mock_s3):
        """Job handles empty result set — no records past due."""
        from core.jobs.cleanup_enhance_audio import cleanup_failed_enhance_audio

        _setup_query_result(mock_supabase, [])

        result = asyncio.get_event_loop().run_until_complete(
            cleanup_failed_enhance_audio()
        )

        assert result == {"processed": 0, "successful": 0, "failed": 0}
        mock_s3.delete_file.assert_not_called()

    def test_successful_s3_delete(self, mock_supabase, mock_s3):
        """Successful S3 delete clears cleanup_scheduled_at and audio_url."""
        from core.jobs.cleanup_enhance_audio import cleanup_failed_enhance_audio

        records = _make_past_due_records(1)
        _setup_query_result(mock_supabase, records)

        result = asyncio.get_event_loop().run_until_complete(
            cleanup_failed_enhance_audio()
        )

        assert result == {"processed": 1, "successful": 1, "failed": 0}
        mock_s3.delete_file.assert_called_once_with(records[0]["audio_url"])

        # Verify DB update was called to clear fields
        update_call = mock_supabase.table.return_value.update
        update_call.assert_called()
        update_args = update_call.call_args[0][0]
        assert update_args["audio_url"] is None
        assert update_args["cleanup_scheduled_at"] is None
        assert "updated_at" in update_args

    def test_failed_s3_delete_leaves_record_for_retry(self, mock_supabase, mock_s3):
        """Failed S3 delete leaves record unchanged — will retry next hour."""
        from core.jobs.cleanup_enhance_audio import cleanup_failed_enhance_audio

        records = _make_past_due_records(1)
        _setup_query_result(mock_supabase, records)

        # S3 delete raises exception
        mock_s3.delete_file.side_effect = ValueError("S3 network error")

        result = asyncio.get_event_loop().run_until_complete(
            cleanup_failed_enhance_audio()
        )

        assert result == {"processed": 1, "successful": 0, "failed": 1}
        mock_s3.delete_file.assert_called_once()
        # DB update should NOT have been called (delete failed)
        mock_supabase.table.return_value.update.assert_not_called()

    def test_mixed_success_and_failure(self, mock_supabase, mock_s3):
        """Job handles mix of successful and failed deletes."""
        from core.jobs.cleanup_enhance_audio import cleanup_failed_enhance_audio

        records = _make_past_due_records(3)
        _setup_query_result(mock_supabase, records)

        # First succeeds, second fails, third succeeds
        mock_s3.delete_file.side_effect = [
            True,
            ValueError("S3 timeout"),
            True,
        ]

        result = asyncio.get_event_loop().run_until_complete(
            cleanup_failed_enhance_audio()
        )

        assert result == {"processed": 3, "successful": 2, "failed": 1}
        assert mock_s3.delete_file.call_count == 3

    def test_large_batch(self, mock_supabase, mock_s3):
        """Job handles 100+ records without issues."""
        from core.jobs.cleanup_enhance_audio import cleanup_failed_enhance_audio

        records = _make_past_due_records(150)
        _setup_query_result(mock_supabase, records)

        result = asyncio.get_event_loop().run_until_complete(
            cleanup_failed_enhance_audio()
        )

        assert result == {"processed": 150, "successful": 150, "failed": 0}
        assert mock_s3.delete_file.call_count == 150

    def test_failed_enhancement_also_cleaned_up(self, mock_supabase, mock_s3):
        """Records with enhancement_status='failed' also get cleaned up."""
        from core.jobs.cleanup_enhance_audio import cleanup_failed_enhance_audio

        records = _make_past_due_records(1, enhancement_status="failed")
        _setup_query_result(mock_supabase, records)

        result = asyncio.get_event_loop().run_until_complete(
            cleanup_failed_enhance_audio()
        )

        assert result == {"processed": 1, "successful": 1, "failed": 0}
        mock_s3.delete_file.assert_called_once_with(records[0]["audio_url"])

    def test_query_failure_returns_zero_counts(self, mock_supabase, mock_s3):
        """If the DB query itself fails, return zero counts gracefully."""
        from core.jobs.cleanup_enhance_audio import cleanup_failed_enhance_audio

        mock_supabase.table.return_value \
            .select.return_value \
            .lt.return_value \
            .not_.is_.return_value \
            .limit.return_value \
            .execute.side_effect = Exception("DB connection lost")

        result = asyncio.get_event_loop().run_until_complete(
            cleanup_failed_enhance_audio()
        )

        assert result == {"processed": 0, "successful": 0, "failed": 0}
        mock_s3.delete_file.assert_not_called()

    def test_uses_service_role(self, mock_supabase, mock_s3):
        """Job uses service role client to bypass RLS."""
        from core.jobs.cleanup_enhance_audio import cleanup_failed_enhance_audio

        _setup_query_result(mock_supabase, [])

        with patch("core.jobs.cleanup_enhance_audio.get_supabase_client") as mock_get:
            mock_get.return_value = mock_supabase
            asyncio.get_event_loop().run_until_complete(
                cleanup_failed_enhance_audio()
            )
            mock_get.assert_called_once_with(use_service_role=True)

    def test_db_update_failure_after_s3_delete(self, mock_supabase, mock_s3):
        """If S3 delete succeeds but DB update fails, record counts as failed."""
        from core.jobs.cleanup_enhance_audio import cleanup_failed_enhance_audio

        records = _make_past_due_records(1)
        _setup_query_result(mock_supabase, records)

        # S3 delete succeeds, but DB update fails
        mock_supabase.table.return_value.update.return_value \
            .eq.return_value.execute.side_effect = Exception("DB write failed")

        result = asyncio.get_event_loop().run_until_complete(
            cleanup_failed_enhance_audio()
        )

        # S3 was deleted but DB update failed — counted as failed
        assert result == {"processed": 1, "successful": 0, "failed": 1}

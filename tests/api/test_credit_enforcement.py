"""
Credit enforcement tests.

Tests for credit checking, deduction, and enforcement across REST and WebSocket.
"""

import pytest
from uuid import uuid4, UUID
from unittest.mock import Mock, patch
from fastapi.testclient import TestClient

from api.app import create_app
from api.billing import (
    estimate_credits,
    estimate_credits_stt,
    estimate_credits_llm,
    estimate_credits_voice_assistant,
    STT_CREDITS_PER_MINUTE,
    LLM_CREDITS_PER_QUERY,
    VOICE_ASSISTANT_CREDITS_PER_UTTERANCE,
)
from api.billing.credit_guard import assert_sufficient_credits, deduct_credits, InsufficientCreditsError
from api.billing.dictation_service import CreditEnforcedDictationService
from api.errors import ApiError
from api.dependencies import get_session_manager
from api.middleware.auth import get_current_user
from api.dependencies import get_current_user_id
from tests.api.conftest import _make_allow_decision


# ================================================================================
# Fixtures
# ================================================================================

@pytest.fixture
def test_client(mock_user_id):
    """FastAPI test client with auth + entitlement gate bypassed."""
    app = create_app()

    _uid_str = str(mock_user_id)

    class _DualUser:
        """Supports both attribute and item access for get_current_user."""
        user_id = _uid_str
        email = "test@example.com"
        def __getitem__(self, key): return getattr(self, key)

    app.dependency_overrides[get_current_user] = _DualUser
    app.dependency_overrides[get_current_user_id] = lambda: mock_user_id

    with patch("api.entitlements.feature_gate.gate_feature", return_value=_make_allow_decision()):
        yield TestClient(app)

    app.dependency_overrides.clear()


@pytest.fixture
def mock_user_id():
    """Mock user ID."""
    return uuid4()


@pytest.fixture
def mock_session_id():
    """Mock session ID."""
    return str(uuid4())


@pytest.fixture
def sample_audio_base64():
    """Sample base64-encoded audio (1 second WAV)."""
    # Minimal WAV header + 1 second of silence at 16kHz, 16-bit mono
    import base64
    import wave
    import io
    
    # Create 1 second of silence
    sample_rate = 16000
    duration = 1.0
    num_frames = int(sample_rate * duration)
    audio_data = b'\x00\x00' * num_frames  # 16-bit silence
    
    # Write to WAV format
    wav_io = io.BytesIO()
    with wave.open(wav_io, 'wb') as wav_file:
        wav_file.setnchannels(1)  # Mono
        wav_file.setsampwidth(2)  # 16-bit
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(audio_data)
    
    wav_bytes = wav_io.getvalue()
    return base64.b64encode(wav_bytes).decode('utf-8')


# ================================================================================
# Test: Credit Estimation
# ================================================================================

class TestCreditEstimation:
    """Test credit estimation logic — V2 rate: 12 credits/min via deprecated alias."""

    def test_zero_duration_zero_credits(self):
        """Test that zero duration = zero credits."""
        assert estimate_credits(0.0) == 0
        assert estimate_credits(-1.0) == 0

    def test_sub_minute_audio_minimum_one_credit(self):
        """Any non-zero audio under 1 minute costs 1 credit (ceil of fractional minute)."""
        assert estimate_credits(0.1) == 1
        assert estimate_credits(0.9) == 1
        assert estimate_credits(1.0) == 1
        assert estimate_credits(1.1) == 1   # 1.1s = 0.018 min → ceil(0.22) = 1
        assert estimate_credits(59.9) == 12  # just under 1 min → ceil(11.98) = 12

    def test_typical_durations_v2_rate(self):
        """V2 rate: 12 credits/min. Validated against Track 22 spec."""
        assert estimate_credits(30.0) == 6    # 0.5 min × 12 = 6
        assert estimate_credits(60.0) == 12   # 1.0 min × 12 = 12
        assert estimate_credits(120.0) == 24  # 2.0 min × 12 = 24
        assert estimate_credits(120.5) == 25  # ceil(2.008 × 12) = ceil(24.1) = 25


class TestEstimateCreditsStt:
    """Test the new STT estimator directly."""

    def test_zero_and_negative_return_zero(self):
        assert estimate_credits_stt(0.0) == 0
        assert estimate_credits_stt(-5.0) == 0

    def test_rate_is_12_per_minute(self):
        assert estimate_credits_stt(60.0) == STT_CREDITS_PER_MINUTE
        assert estimate_credits_stt(120.0) == STT_CREDITS_PER_MINUTE * 2

    def test_partial_minute_rounded_up(self):
        assert estimate_credits_stt(61.0) == 13   # ceil(61/60 × 12) = ceil(12.2) = 13
        assert estimate_credits_stt(30.0) == 6    # ceil(0.5 × 12) = 6

    def test_minimum_is_one_for_any_nonzero_audio(self):
        assert estimate_credits_stt(0.01) == 1

    def test_deprecated_alias_matches(self):
        """estimate_credits() must be identical to estimate_credits_stt()."""
        for secs in [0.0, 1.0, 30.0, 60.0, 90.5, 120.0]:
            assert estimate_credits(secs) == estimate_credits_stt(secs)


class TestEstimateCreditsLlm:
    """Test the LLM credit estimator."""

    def test_single_query_default(self):
        assert estimate_credits_llm() == LLM_CREDITS_PER_QUERY

    def test_multiple_queries(self):
        assert estimate_credits_llm(3) == 3 * LLM_CREDITS_PER_QUERY

    def test_zero_queries(self):
        assert estimate_credits_llm(0) == 0

    def test_negative_queries_treated_as_zero(self):
        assert estimate_credits_llm(-1) == 0


class TestEstimateCreditsVoiceAssistant:
    """Test the voice assistant credit estimator."""

    def test_single_utterance_default(self):
        assert estimate_credits_voice_assistant() == VOICE_ASSISTANT_CREDITS_PER_UTTERANCE

    def test_multiple_utterances(self):
        assert estimate_credits_voice_assistant(4) == 4 * VOICE_ASSISTANT_CREDITS_PER_UTTERANCE

    def test_zero_utterances(self):
        assert estimate_credits_voice_assistant(0) == 0

    def test_negative_utterances_treated_as_zero(self):
        assert estimate_credits_voice_assistant(-2) == 0


# ================================================================================
# Test: Credit Guard
# ================================================================================

class TestCreditGuard:
    """Test credit checking and deduction."""
    
    @patch('api.billing.credit_guard._resolve_internal_user_id')
    @patch('api.billing.credit_guard.get_supabase_admin')
    def test_sufficient_credits_passes(self, mock_supabase, _mock_resolve, mock_user_id):
        """Test that sufficient credits pass check."""
        # Mock Supabase response
        mock_client = Mock()
        mock_supabase.return_value = mock_client
        mock_client.table.return_value.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value.data = {
            "transcription_credits": 100
        }
        
        # Should not raise
        assert_sufficient_credits(mock_user_id, 50)
    
    @patch('api.billing.credit_guard._resolve_internal_user_id')
    @patch('api.billing.credit_guard.get_supabase_admin')
    def test_insufficient_credits_raises(self, mock_supabase, _mock_resolve, mock_user_id):
        """Test that insufficient credits raise error."""
        # Mock Supabase response
        mock_client = Mock()
        mock_supabase.return_value = mock_client
        mock_client.table.return_value.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value.data = {
            "transcription_credits": 10
        }
        
        # Should raise
        with pytest.raises(InsufficientCreditsError) as exc_info:
            assert_sufficient_credits(mock_user_id, 50)
        
        assert exc_info.value.required == 50
        assert exc_info.value.available == 10
    
    @patch('api.billing.credit_guard.get_supabase_admin')
    def test_zero_credits_exact_match(self, mock_supabase, mock_user_id):
        """Test that zero credits with zero required passes."""
        # Mock Supabase response
        mock_client = Mock()
        mock_supabase.return_value = mock_client
        mock_client.table.return_value.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value.data = {
            "transcription_credits": 0
        }
        
        # Should not raise (no credits needed)
        assert_sufficient_credits(mock_user_id, 0)
    
    @patch('api.billing.credit_guard._resolve_internal_user_id')
    @patch('api.billing.credit_guard.get_supabase_admin')
    def test_deduct_credits_success(self, mock_supabase, _mock_resolve, mock_user_id):
        """Test successful credit deduction."""
        # Mock Supabase responses
        mock_client = Mock()
        mock_supabase.return_value = mock_client
        
        # Mock RPC response
        mock_client.rpc.return_value.execute.return_value.data = [True]
        
        # Mock usage_events insert
        mock_client.table.return_value.insert.return_value.execute.return_value.data = [{"event_id": "123"}]
        
        # Should not raise
        deduct_credits(mock_user_id, 10, "transcription", uuid4())


# ================================================================================
# Test: REST Endpoint Credit Enforcement
# ================================================================================

class TestRESTCreditEnforcement:
    """Test credit enforcement in REST /dictation endpoint."""
    
    @patch('api.routers.dictation.CreditEnforcedDictationService.transcribe_with_credits')
    def test_rest_insufficient_credits_402(
        self, mock_transcribe, test_client, mock_user_id, mock_session_id, sample_audio_base64
    ):
        """Test REST endpoint returns 402 on insufficient credits."""
        # Mock credit enforcement raises ApiError
        mock_transcribe.side_effect = ApiError(
            code="INSUFFICIENT_CREDITS",
            message="You have no remaining voice credits.",
            status_code=402
        )

        # Use real in-memory session manager — create a real session first
        session_resp = test_client.post("/sessions")
        real_session_id = session_resp.json()["session_id"]
        
        # Make request with real session id
        response = test_client.post(
            "/dictation",
            headers={"X-Session-Id": real_session_id},
            json={"audio_base64": sample_audio_base64}
        )
        
        # Should return 402
        assert response.status_code == 402
        assert "INSUFFICIENT_CREDITS" in response.json()["detail"]["error"]
    
    @patch('api.routers.dictation.CreditEnforcedDictationService.transcribe_with_credits')
    def test_rest_success_deducts_credits(
        self, mock_transcribe, test_client, mock_user_id, mock_session_id, sample_audio_base64
    ):
        """Test REST endpoint deducts credits on success."""
        # Create a real session
        session_resp = test_client.post("/sessions")
        real_session_id = session_resp.json()["session_id"]

        # Mock successful transcription — use a proper Transcript object
        from core.transcript.models import Transcript, TranscriptSegment
        from datetime import datetime
        seg = TranscriptSegment(segment_id="s1", text="test transcript", start_time=0.0, end_time=1.0)
        mock_transcript = Transcript(
            transcript_id=str(uuid4()),
            segments=[seg],
            version=1,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        mock_transcribe.return_value = (mock_transcript, Mock())
        
        # Make request
        response = test_client.post(
            "/dictation",
            headers={"X-Session-Id": real_session_id},
            json={"audio_base64": sample_audio_base64}
        )
        
        # Should return 200
        assert response.status_code == 200
        assert response.json()["transcript"] == "test transcript"
        
        # Verify credit service was called
        mock_transcribe.assert_called_once()


# ================================================================================
# Test: WebSocket Credit Enforcement
# ================================================================================

class TestWebSocketCreditEnforcement:
    """Test credit enforcement in WebSocket streaming."""
    
    @pytest.mark.skip(
        reason="BUG-BE-03: handle_dictation removed in Phase 16.2 — "
               "streaming credit enforcement redesign required per Design Agent audit. "
               "CreditEnforcedDictationService exists at api/billing/dictation_service.py "
               "but is no longer wired to streaming/adapters.py. "
               "New tests needed against charge_streaming_session_credits() flow."
    )
    @patch('streaming.adapters.CreditEnforcedDictationService.transcribe_with_credits')
    @patch('streaming.adapters._persistent_session_manager')
    def test_websocket_insufficient_credits_error_message(
        self, mock_persistent_mgr, mock_transcribe, mock_user_id, mock_session_id
    ):
        """Test WebSocket sends error message on insufficient credits."""
        from streaming.adapters import handle_dictation
        
        # Mock session owner
        mock_persistent_mgr.get_session_owner.return_value = str(mock_user_id)
        
        # Mock credit enforcement raises ApiError
        mock_transcribe.side_effect = ApiError(
            code="INSUFFICIENT_CREDITS",
            message="You have no remaining voice credits.",
            status_code=402
        )
        
        # Should raise ApiError (handled by websocket transport)
        with pytest.raises(ApiError):
            handle_dictation(b"fake_audio_bytes", mock_session_id)
    
    @pytest.mark.skip(
        reason="BUG-BE-03: handle_dictation removed in Phase 16.2 — "
               "streaming credit enforcement redesign required per Design Agent audit. "
               "CreditEnforcedDictationService exists at api/billing/dictation_service.py "
               "but is no longer wired to streaming/adapters.py. "
               "New tests needed against charge_streaming_session_credits() flow."
    )
    @patch('streaming.adapters.CreditEnforcedDictationService.transcribe_with_credits')
    @patch('streaming.adapters._persistent_session_manager')
    def test_websocket_no_transcript_on_insufficient_credits(
        self, mock_persistent_mgr, mock_transcribe, mock_user_id, mock_session_id
    ):
        """Test WebSocket does NOT emit transcript on insufficient credits."""
        from streaming.adapters import handle_dictation
        
        # Mock session owner
        mock_persistent_mgr.get_session_owner.return_value = str(mock_user_id)
        
        # Mock credit enforcement raises ApiError
        mock_transcribe.side_effect = ApiError(
            code="INSUFFICIENT_CREDITS",
            message="You have no remaining voice credits.",
            status_code=402
        )
        
        # Should raise (no transcript returned)
        with pytest.raises(ApiError):
            result = handle_dictation(b"fake_audio_bytes", mock_session_id)
            # If we reach here, test fails
            pytest.fail("Should have raised ApiError")


# ================================================================================
# Test: No Deduction on Failure
# ================================================================================

class TestNoDeductionOnFailure:
    """Test that credits are NOT deducted on transcription failure."""
    
    @patch('api.billing.dictation_service.dictation_from_audio')
    @patch('api.billing.dictation_service.assert_sufficient_credits')
    @patch('api.billing.dictation_service.deduct_credits')
    @patch('api.billing.dictation_service.get_audio_duration_seconds')
    def test_transcription_failure_no_deduction(
        self, mock_duration, mock_deduct, mock_check, mock_pipeline, mock_user_id
    ):
        """Test that failed transcription does NOT deduct credits."""
        # Mock audio duration
        mock_duration.return_value = 10.0
        
        # Mock credit check passes
        mock_check.return_value = None
        
        # Mock transcription FAILS
        mock_pipeline.side_effect = Exception("STT engine failed")
        
        # Mock transcript service
        mock_service = Mock()
        
        # Attempt transcription
        with pytest.raises(Exception, match="STT engine failed"):
            CreditEnforcedDictationService.transcribe_with_credits(
                audio_base64="AAAAAA==",  # valid base64 (4 null bytes); duration is mocked
                user_id=mock_user_id,
                transcript_service=mock_service,
                related_id=None
            )
        
        # Verify deduct_credits was NEVER called
        mock_deduct.assert_not_called()


# ================================================================================
# Test: Concurrency Safety
# ================================================================================

class TestConcurrencySafety:
    """Test that concurrent requests are handled safely."""
    
    @patch('api.billing.credit_guard._resolve_internal_user_id')
    @patch('api.billing.credit_guard.get_supabase_admin')
    def test_concurrent_requests_atomic(self, mock_supabase, mock_resolve, mock_user_id):
        """Test that concurrent requests use atomic operations."""
        # _resolve_internal_user_id must return mock_user_id so the RPC assertion matches.
        mock_resolve.return_value = mock_user_id
        mock_client = Mock()
        mock_supabase.return_value = mock_client
        
        # Mock RPC response (atomic operation)
        mock_client.rpc.return_value.execute.return_value.data = [True]
        mock_client.table.return_value.insert.return_value.execute.return_value.data = [{"event_id": "123"}]
        
        # Call deduct_credits
        deduct_credits(mock_user_id, 10, "transcription", None)
        
        # Verify RPC was called (atomic operation)
        mock_client.rpc.assert_called_once_with(
            "decrement_user_credits",
            {"p_user_id": str(mock_user_id), "p_amount": 10}
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

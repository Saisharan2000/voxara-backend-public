"""
Dictation service with credit enforcement (Slice 7 only).

Shared by REST and WebSocket adapters - ensures uniform credit policy.
"""

import logging
import base64
import tempfile
import os
# Note: NamedTemporaryFile not used — mkstemp avoids auto-open file handle leak
from uuid import UUID
from typing import Tuple

from api.billing import estimate_credits_stt, assert_sufficient_credits, deduct_credits, InsufficientCreditsError
from api.billing.audio_utils import get_audio_duration_seconds
from api.errors import ApiError
from core.pipelines.dictation_pipeline import dictation_from_audio
from core.transcript.models import Transcript
from core.pipelines.stt_pipeline import PipelineMetrics
from core.audio.interface import AudioIngestionService, AudioInput
from core.stt.interface import STTEngine, STTResult
from core.stt.nova2_engine import Nova2Engine
from core.postprocess.pipeline import DefaultPostProcessor

logger = logging.getLogger(__name__)


# Minimal stub for AudioIngestionService (MVP only)
class StubAudioIngestionService:
    """Minimal audio ingestion stub for MVP testing."""
    
    def validate(self, audio_path: str) -> AudioInput:
        """
        Minimal validation - assumes audio is valid.
        Real implementation would check format, duration, sample rate.
        """
        return AudioInput(
            path=audio_path,
            format="wav",
            duration_seconds=0.0,  # Will be calculated by STT
            sample_rate=16000
        )


# Minimal stub for STTEngine (MVP only - no real transcription)
class StubSTTEngine:
    """Minimal STT stub for MVP testing without Deepgram API."""
    
    def transcribe(self, audio_path: str) -> STTResult:
        """
        Returns a dummy transcript for testing.
        Real implementation would call Deepgram Nova2.
        """
        logger.info(f"[STUB] Transcribing audio from: {audio_path}")
        return STTResult(
            text="This is a test transcription from the stub STT engine.",
            language="en",
            confidence=1.0
        )


class CreditEnforcedDictationService:
    """
    Dictation service with credit enforcement.
    
    Wraps frozen dictation_from_audio pipeline with credit checks.
    Used by both REST and WebSocket to ensure uniform billing.
    """
    
    @staticmethod
    def transcribe_with_credits(
        audio_base64: str,
        user_id: UUID,
        transcript_service,
        related_id: UUID | None = None
    ) -> Tuple[Transcript, PipelineMetrics]:
        """
        Perform transcription with credit enforcement.
        
        Flow:
        1. Extract audio duration
        2. Estimate credit cost
        3. Check sufficient credits (PRE-CHECK)
        4. Perform transcription
        5. Deduct credits ONLY on success (POST-DEDUCTION)
        
        Args:
            audio_base64: Base64-encoded audio data.
            user_id: User ID from auth.users.
            transcript_service: Transcript service from session manager.
            related_id: Optional related resource ID (session_id, etc).
            
        Returns:
            Tuple of (Transcript, PipelineMetrics)
            
        Raises:
            InsufficientCreditsError: If user has insufficient credits.
            ValueError: If audio format is invalid.
            Exception: If transcription fails.
        """
        # Step 1: Extract audio duration
        try:
            audio_duration = get_audio_duration_seconds(audio_base64)
            logger.info(f"Audio duration: {audio_duration:.2f}s")
        except Exception as e:
            logger.error(f"Failed to extract audio duration: {e}")
            raise ValueError(f"Invalid audio format: {e}")
        
        # Step 2: Estimate credit cost
        estimated_credits = estimate_credits_stt(audio_duration)
        logger.info(f"Estimated credits for {audio_duration:.2f}s: {estimated_credits}")
        
        # Step 3: Pre-check credits (BEFORE transcription)
        try:
            assert_sufficient_credits(user_id, estimated_credits)
        except InsufficientCreditsError as e:
            # Map to neutral API error (boundary contract)
            raise ApiError(
                code="INSUFFICIENT_CREDITS",
                message="You have no remaining voice credits.",
                status_code=402
            )
        
        # Step 4: Perform transcription (frozen pipeline)
        # Save base64 audio to temporary file for pipeline
        audio_bytes = base64.b64decode(audio_base64)
        audio_path = None

        try:
            # Write MPEG-4/AAC container bytes to a temp file.
            # Both Android (MPEG_4/AAC) and iOS (MPEG4AAC) produce
            # containerised audio that Deepgram reads natively via the
            # prerecorded API.  Use mkstemp (unbuffered fd) instead of
            # NamedTemporaryFile to avoid the auto-open handle and the
            # Windows "file in use" deletion race.
            fd, audio_path = tempfile.mkstemp(suffix='.m4a')
            with os.fdopen(fd, 'wb') as _f:
                _f.write(audio_bytes)
            
            # Instantiate required services (composition completion fix)
            audio_ingestion = StubAudioIngestionService()
            
            # Require Deepgram API key for STT
            deepgram_api_key = os.getenv("DEEPGRAM_API_KEY")
            if not deepgram_api_key:
                logger.error("[STT] DEEPGRAM_API_KEY not configured")
                raise ValueError(
                    "Speech-to-text service unavailable. "
                    "Deepgram API configuration is missing. Please contact support."
                )
            
            stt_engine = Nova2Engine(api_key=deepgram_api_key)
            post_processor = DefaultPostProcessor()
            
            # Call frozen pipeline with all required dependencies
            transcript, metrics = dictation_from_audio(
                audio_path=audio_path,
                audio_ingestion=audio_ingestion,
                stt_engine=stt_engine,
                post_processor=post_processor
            )
        except Exception as e:
            logger.error(f"Transcription failed: {e}")
            # DO NOT deduct credits on failure
            raise
        finally:
            # Clean up temporary file
            if audio_path and os.path.exists(audio_path):
                try:
                    os.unlink(audio_path)
                except Exception as cleanup_error:
                    logger.warning(f"Failed to cleanup temp file: {cleanup_error}")
        
        # Step 5: Deduct credits ONLY on success (POST-DEDUCTION)
        try:
            deduct_credits(
                user_id=user_id,
                amount=estimated_credits,
                event_type="transcription",
                related_id=related_id
            )
            logger.info(f"Deducted {estimated_credits} credits from user {user_id}")
        except Exception as e:
            logger.error(f"Credit deduction failed: {e}")
            # Transcription succeeded but billing failed - this is a system error
            logger.critical(
                f"BILLING ERROR: Transcription succeeded but credit deduction failed for user {user_id}"
            )
            # Continue - transcript is valid, billing issue will be investigated
        
        return transcript, metrics

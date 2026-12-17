"""
STT Router — Deepgram batch transcription for non-English Premium users.

POST /stt/transcribe:
  Accepts audio file + language code + consent_id, returns transcribed text
  via Deepgram Nova-3. Requires paid plan and valid consent for non-English.
  Deducts credits based on audio duration.

  Path B Stage 5: Non-English requires consent_id referencing an active
  (within 24h) consent_signatures record with matching language_code.
  Audio is sent directly to Deepgram — never stored on our infrastructure.
"""
import logging
import os
from datetime import datetime, timezone, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from uuid import UUID

from api.dependencies import get_current_user_id
from api.entitlements.models import PlanId
from api.billing import estimate_credits_stt, deduct_credits
from api.billing.credit_guard import assert_sufficient_credits, InsufficientCreditsError
from core.database.connection import get_supabase_client
from core.database.async_utils import run_sync

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/stt", tags=["STT"])

# 8 launch languages → Deepgram locale codes
SUPPORTED_LANGUAGES = {"en", "es", "fr", "pt", "zh", "de", "ja", "it"}

DEEPGRAM_LANGUAGE_MAP = {
    "en": "en",
    "es": "es-419",
    "fr": "fr",
    "de": "de",
    "pt": "pt-BR",
    "it": "it",
    "zh": "zh",
    "ja": "ja",
}

MAX_AUDIO_SIZE = 25 * 1024 * 1024  # 25 MB


class TranscribeResponse(BaseModel):
    text: str
    language: str
    confidence: Optional[float] = None
    duration_seconds: Optional[float] = None
    credits_deducted: int = 0


def _get_user_plan_id(client, user_id: UUID) -> PlanId:
    """Resolve PlanId from users table via internal user ID."""
    row = (
        client.table("users")
        .select("plan_id")
        .eq("id", str(user_id))
        .maybe_single()
        .execute()
    )
    if row and row.data:
        mapping = {
            "free": PlanId.FREE,
            "student_pro": PlanId.STUDENT,
            "professional_pro": PlanId.PROFESSIONAL,
            "power": PlanId.POWER,
            "power_unlimited": PlanId.POWER_UNLIMITED,
        }
        return mapping.get(row.data.get("plan_id", "free"), PlanId.FREE)
    return PlanId.FREE


async def _resolve_internal_user_id(client, auth_uid: UUID) -> UUID:
    """Resolve auth UUID → internal users.id."""
    result = await run_sync(
        lambda: client.table("users")
        .select("id")
        .eq("supabase_user_id", str(auth_uid))
        .maybe_single()
        .execute()
    )
    if not result or not result.data:
        raise HTTPException(status_code=404, detail="User not found")
    return UUID(result.data["id"])


CONSENT_VALIDITY_HOURS = 24


@router.post("/transcribe", response_model=TranscribeResponse)
async def transcribe_audio(
    audio: UploadFile = File(...),
    language: str = Form(default="en"),
    consent_id: Optional[str] = Form(default=None),
    user_id: UUID = Depends(get_current_user_id),
):
    """
    Batch-transcribe audio via Deepgram Nova-3.

    Used by the frontend when recording in a non-English language
    (on-device Whisper is English-only for quality).
    Requires a paid plan and valid consent for non-English languages.
    Audio is sent directly to Deepgram — never stored on our infrastructure.
    """
    # Validate language code
    if language not in SUPPORTED_LANGUAGES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported language: {language}. Supported: {sorted(SUPPORTED_LANGUAGES)}",
        )

    client = get_supabase_client()
    internal_user_id = await _resolve_internal_user_id(client, user_id)

    # Non-English requires paid plan + valid consent
    if language != "en":
        plan_id = _get_user_plan_id(client, internal_user_id)
        if plan_id == PlanId.FREE:
            raise HTTPException(
                status_code=403,
                detail={
                    "error": "paid_plan_required",
                    "message": "Upgrade to transcribe in non-English languages",
                    "upgrade_prompt": True,
                },
            )

        # Stage 5: Verify consent for non-English cloud transcription
        if not consent_id:
            raise HTTPException(
                status_code=422,
                detail="consent_id is required for non-English transcription",
            )

        consent_row = await run_sync(
            lambda: client.table("consent_signatures")
            .select("id, user_id, action_type, language_code, created_at, revoked_at")
            .eq("id", consent_id)
            .maybe_single()
            .execute()
        )

        if not consent_row or not consent_row.data:
            raise HTTPException(status_code=422, detail="Consent record not found")

        consent = consent_row.data

        # Verify user owns this consent
        if consent["user_id"] != str(internal_user_id):
            raise HTTPException(status_code=403, detail="Consent does not belong to this user")

        # Verify action type is appropriate
        valid_actions = {"upload_audio_non_english", "upload_audio_lexi_voice"}
        if consent["action_type"] not in valid_actions:
            raise HTTPException(status_code=422, detail="Consent action type does not authorize cloud transcription")

        # Verify language matches
        if consent.get("language_code") != language:
            raise HTTPException(
                status_code=422,
                detail=f"Consent is for language '{consent.get('language_code')}', not '{language}'",
            )

        # Verify consent is not expired (24h window)
        created_at = datetime.fromisoformat(consent["created_at"].replace("Z", "+00:00"))
        if datetime.now(timezone.utc) - created_at > timedelta(hours=CONSENT_VALIDITY_HOURS):
            raise HTTPException(status_code=422, detail="Consent has expired (24-hour window). Please re-consent.")

        # Verify consent is not revoked
        if consent.get("revoked_at"):
            raise HTTPException(status_code=422, detail="Consent has been revoked")

    # Read and validate audio
    audio_bytes = await audio.read()
    if len(audio_bytes) > MAX_AUDIO_SIZE:
        raise HTTPException(status_code=413, detail="Audio file exceeds 25 MB limit")
    if len(audio_bytes) == 0:
        raise HTTPException(status_code=400, detail="Empty audio file")

    # Call Deepgram Nova-3
    deepgram_key = os.getenv("DEEPGRAM_API_KEY")
    if not deepgram_key:
        raise HTTPException(status_code=500, detail="STT service not configured")

    try:
        from deepgram import DeepgramClient, PrerecordedOptions

        dg_language = DEEPGRAM_LANGUAGE_MAP.get(language, language)
        dg_client = DeepgramClient(deepgram_key)
        options = PrerecordedOptions(
            model="nova-3",
            language=dg_language,
            smart_format=True,
            punctuate=True,
            diarize=False,
            utterances=False,
        )

        dg_response = await run_sync(
            lambda: dg_client.listen.rest.v("1").transcribe_file(
                {"buffer": audio_bytes},
                options,
                # Opt OUT of Deepgram's Model Improvement Partnership (MIP) program.
                # MIP is opt-OUT BY DEFAULT — without this flag Deepgram may retain
                # the audio and use it to train/improve its models. mip_opt_out=true
                # keeps data only for the duration of the request, which is required
                # for our "providers don't train on your content" privacy posture.
                # Passed via `addons` (query param) because the 3.11.0 SDK's
                # PrerecordedOptions has no mip_opt_out field.
                addons={"mip_opt_out": "true"},
            )
        )

        channel = dg_response.results.channels[0]
        alt = channel.alternatives[0]
        text = alt.transcript
        confidence = alt.confidence if hasattr(alt, "confidence") else None

        # Extract duration from Deepgram metadata
        duration_seconds = None
        if hasattr(dg_response, "metadata") and hasattr(dg_response.metadata, "duration"):
            duration_seconds = dg_response.metadata.duration

        if not text or not text.strip():
            raise RuntimeError("Deepgram returned empty transcript")

    except HTTPException:
        raise
    except Exception as exc:
        logger.error("[STT] Deepgram batch transcription failed: %s", exc)
        raise HTTPException(
            status_code=502,
            detail="Transcription service unavailable. Please try again.",
        )

    # Deduct credits based on actual audio duration
    credits_deducted = 0
    if duration_seconds and duration_seconds > 0:
        try:
            credits_needed = estimate_credits_stt(int(duration_seconds))
            await run_sync(
                deduct_credits, user_id, credits_needed, "stt_cloud", None
            )
            credits_deducted = credits_needed
        except Exception as deduct_err:
            logger.error("[STT] Credit deduction failed (non-fatal): %s", deduct_err)

    return TranscribeResponse(
        text=text,
        language=language,
        confidence=confidence,
        duration_seconds=duration_seconds,
        credits_deducted=credits_deducted,
    )

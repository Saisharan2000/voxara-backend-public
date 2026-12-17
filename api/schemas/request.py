"""
Request schemas for Slice 7 API.

These validate REQUEST SHAPE ONLY (types, fields, lengths).
NO semantic validation. NO business logic.
"""

from pydantic import BaseModel, Field


class EditRequest(BaseModel):
    """Request body for voice edit commands."""
    utterance: str = Field(
        min_length=1,
        max_length=500,
        description="Voice command to execute"
    )


class DictationRequest(BaseModel):
    """Request body for dictation (audio → transcript)."""
    audio_base64: str = Field(
        min_length=1,
        description="Base64-encoded audio data"
    )

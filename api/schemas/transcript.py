"""
Transcript request/response schemas for Track 9 Phase 9.1.
Updated for v1.0 encryption: AES-256-GCM encrypted transcripts.

Provides Pydantic models for transcript CRUD operations and search.
"""

from pydantic import BaseModel, Field
from typing import Optional, List
from uuid import UUID
from datetime import datetime


# ============================================================================
# REQUEST SCHEMAS
# ============================================================================

class TranscriptCreate(BaseModel):
    """Request body for creating a transcript (encrypted)."""
    # Encrypted transcript (base64-encoded AES-256-GCM)
    encrypted_text: str = Field(
        description="Base64-encoded AES-256-GCM ciphertext of transcript"
    )
    encryption_iv: str = Field(
        description="Base64-encoded 12-byte IV/nonce"
    )
    encryption_auth_tag: str = Field(
        description="Base64-encoded 16-byte GCM auth tag"
    )
    encryption_key: str = Field(
        description="Base64-encoded 32-byte AES-256 key (zeroed after use)"
    )
    audio_url: Optional[str] = Field(
        None,
        description="S3 URL for audio file"
    )
    audio_duration_seconds: Optional[int] = Field(
        None,
        ge=0,
        description="Duration of audio in seconds"
    )
    file_size_bytes: Optional[int] = Field(
        None,
        ge=0,
        description="Audio file size in bytes — used for storage quota accounting"
    )
    recording_format: Optional[str] = Field(
        default="m4a",
        pattern=r"^(wav|m4a)$",
        description="Audio recording format — 'wav' for PCM, 'm4a' for AAC"
    )
    language: str = Field(
        default="en",
        min_length=2,
        max_length=5,
        description="BCP-47 language code for transcription (e.g. 'en', 'es', 'fr')"
    )
    # Encrypted search terms (extracted on-device, encrypted before upload)
    encrypted_search_terms: Optional[str] = Field(
        None,
        description="Base64-encoded AES-256-GCM ciphertext of JSON search terms array"
    )
    search_terms_iv: Optional[str] = Field(
        None,
        description="Base64-encoded 12-byte IV for search terms encryption"
    )
    search_terms_auth_tag: Optional[str] = Field(
        None,
        description="Base64-encoded 16-byte auth tag for search terms encryption"
    )
    bookmarks: Optional[List[int]] = Field(
        None,
        description="Voice bookmark timestamps in seconds from recording start (max 50)"
    )
    weather: Optional[str] = Field(
        None,
        description="Captured device weather at record time: clear | rain | cloud | snow"
    )
    # Idempotency + offline sync (migration 059)
    client_recording_id: Optional[UUID] = Field(
        None,
        description="Client-generated idempotency key (UUID per recording). "
                    "Retried POSTs with the same key return the existing row "
                    "instead of creating a duplicate."
    )
    recorded_at: Optional[datetime] = Field(
        None,
        description="Original capture time on the device (for late-synced "
                    "offline notes). Used as the row's created_at; clamped to "
                    "server time if more than ~5 minutes in the future."
    )


class TranscriptUpdate(BaseModel):
    """Request body for updating a transcript (encrypted)."""
    # Encrypted edited text (base64-encoded AES-256-GCM)
    encrypted_text: Optional[str] = Field(
        None,
        description="Base64-encoded AES-256-GCM ciphertext of edited transcript"
    )
    encryption_iv: Optional[str] = Field(
        None,
        description="Base64-encoded 12-byte IV/nonce"
    )
    encryption_auth_tag: Optional[str] = Field(
        None,
        description="Base64-encoded 16-byte GCM auth tag"
    )
    encryption_key: Optional[str] = Field(
        None,
        description="Base64-encoded 32-byte AES-256 key (required if updating text)"
    )
    audio_url: Optional[str] = Field(
        None,
        description="Updated S3 URL (if changed)"
    )
    audio_duration_seconds: Optional[int] = Field(
        None,
        ge=0,
        description="Updated audio duration"
    )


class TranscriptSearchParams(BaseModel):
    """Query parameters for transcript search."""
    q: str = Field(
        min_length=1,
        max_length=500,
        description="Search query"
    )
    limit: int = Field(
        default=50,
        ge=1,
        le=100,
        description="Maximum number of results"
    )
    offset: int = Field(
        default=0,
        ge=0,
        description="Pagination offset"
    )


# ============================================================================
# RESPONSE SCHEMAS
# ============================================================================

class TranscriptResponse(BaseModel):
    """Response schema for a single transcript (encrypted at rest)."""
    id: UUID
    user_id: UUID
    # Encrypted fields (base64-encoded) — frontend decrypts client-side
    encrypted_text: Optional[str] = None
    encryption_iv: Optional[str] = None
    encryption_auth_tag: Optional[str] = None
    # Enhanced transcript (also encrypted)
    encrypted_enhanced_text: Optional[str] = None
    enhanced_iv: Optional[str] = None
    enhanced_auth_tag: Optional[str] = None
    # Encrypted search terms (frontend decrypts client-side for keyword matching)
    encrypted_search_terms: Optional[str] = None
    search_terms_iv: Optional[str] = None
    search_terms_auth_tag: Optional[str] = None
    # Metadata (not encrypted)
    audio_url: Optional[str] = None
    audio_duration_seconds: Optional[int] = None
    language: str = "en"
    bookmarks: List[int] = []
    weather: Optional[str] = None
    audio_upload_url: Optional[dict] = None
    enhancement_status: Optional[str] = None
    enhanced_at: Optional[datetime] = None
    # Echoed idempotency key — client uses its presence to dedupe local
    # pending rows against server rows (migration 059).
    client_recording_id: Optional[UUID] = None
    is_encrypted: bool = True
    created_at: datetime
    updated_at: datetime
    is_deleted: bool

    class Config:
        from_attributes = True


class TranscriptListResponse(BaseModel):
    """Response schema for transcript list."""
    transcripts: List[TranscriptResponse]
    total: int
    limit: int
    offset: int


class TranscriptSearchResult(BaseModel):
    """Search result for a single transcript."""
    id: UUID
    user_id: UUID
    score: float  # Relevance score (0.0-1.0)
    created_at: datetime

    class Config:
        from_attributes = True


class TranscriptSearchResponse(BaseModel):
    """Response schema for search results."""
    results: List[TranscriptSearchResult]
    total: int
    query: str
    search_mode: str  # 'keyword' or 'semantic'

"""
Response schemas for Slice 7 API.

These define HTTP response shapes.
NO business logic. Use domain error messages directly.
"""

from pydantic import BaseModel
from typing import Optional


class SessionResponse(BaseModel):
    """Response for session creation."""
    session_id: str


class SessionCloseResponse(BaseModel):
    """Response for session closure."""
    status: str


class TranscriptResponse(BaseModel):
    """Response containing transcript data."""
    transcript: str
    version: int
    session_status: str


class EditResultResponse(BaseModel):
    """Response for edit operations."""
    status: str  # "success" | "rejected" | "noop"
    message: Optional[str] = None
    transcript: Optional[str] = None
    version: Optional[int] = None


class ErrorResponse(BaseModel):
    """Standard error response."""
    error: str
    message: str


class HealthResponse(BaseModel):
    """Health check response."""
    status: str

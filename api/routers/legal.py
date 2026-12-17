"""
Legal Consent API Router

Endpoints for ToS acceptance, re-consent, and consent status.
Part of Track 8 Phase 8.2 - Legal Consent System.
"""

from fastapi import APIRouter, HTTPException, Request, Depends
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any, List
from uuid import UUID

from api.services.consent_service import ConsentService
from api.dependencies import get_current_user_id
from core.database.connection import get_supabase_client
from core.config.legal_config import CURRENT_TOS_VERSION, get_tos_url


router = APIRouter(prefix="/legal", tags=["legal"])


# ============================================================================
# REQUEST/RESPONSE SCHEMAS
# ============================================================================

class AcceptToSRequest(BaseModel):
    """Request body for ToS acceptance."""
    tos_version: Optional[str] = Field(None, description="ToS version to accept (defaults to current)")
    device_info: Optional[Dict[str, Any]] = Field(None, description="Optional device fingerprint")


class AcceptToSResponse(BaseModel):
    """Response for ToS acceptance."""
    status: str
    user_id: str
    tos_version: str
    consent_timestamp: str
    consent_method: str
    tos_url: str


class ConsentStatusResponse(BaseModel):
    """Response for consent status check."""
    user_id: str
    has_consented: bool
    needs_reconsent: bool
    current_version: Optional[str]
    latest_version: str
    consent_timestamp: Optional[str] = None


class ConsentHistoryEntry(BaseModel):
    """Single consent history entry."""
    id: str
    tos_version: str
    consent_timestamp: str
    consent_method: str
    ip_address: str
    user_agent: str


class ConsentHistoryResponse(BaseModel):
    """Response for consent history."""
    user_id: str
    count: int
    entries: List[ConsentHistoryEntry]


class ToSVersionInfo(BaseModel):
    """Information about a ToS version."""
    version: str
    is_current: bool
    published_at: str
    requires_reconsent: bool
    url: str


# ============================================================================
# DEPENDENCIES
# ============================================================================

def get_consent_service() -> ConsentService:
    """Dependency injection for ConsentService."""
    client = get_supabase_client(use_service_role=True)
    return ConsentService(client)


# ============================================================================
# ENDPOINTS
# ============================================================================

@router.post("/accept-tos", response_model=AcceptToSResponse)
async def accept_tos(
    request: Request,
    body: AcceptToSRequest,
    user_id: UUID = Depends(get_current_user_id),
    service: ConsentService = Depends(get_consent_service)
):
    """
    Accept or re-accept Terms of Service.

    This endpoint is used for:
    - Initial ToS acceptance during signup
    - Re-acceptance when ToS is updated

    Captures IP address and device fingerprint for legal compliance.
    """
    try:
        # Extract IP and user-agent from request
        ip_address = request.client.host
        user_agent = request.headers.get("user-agent", "Unknown")

        # Extract device info from headers
        device_info = body.device_info or service.extract_device_info_from_request(dict(request.headers))

        # Check if this is initial consent or re-consent by querying existing status
        consent_status = service.check_consent_status(user_id)
        current_version = consent_status.get('current_version')
        
        if current_version:
            # Re-consent
            result = await service.capture_reconsent(
                user_id=user_id,
                ip_address=ip_address,
                user_agent=user_agent,
                device_info=device_info,
                previous_version=current_version
            )
        else:
            # Initial consent
            result = await service.capture_signup_consent(
                user_id=user_id,
                ip_address=ip_address,
                user_agent=user_agent,
                device_info=device_info,
                tos_version=body.tos_version
            )
        
        return AcceptToSResponse(
            status="accepted",
            user_id=result['user_id'],
            tos_version=result['tos_version'],
            consent_timestamp=result['consent_timestamp'],
            consent_method=result['consent_method'],
            tos_url=get_tos_url(result['tos_version'])
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"ToS acceptance failed: {str(e)}")


@router.get("/consent-status", response_model=ConsentStatusResponse)
async def get_consent_status(
    user_id: UUID = Depends(get_current_user_id),
    service: ConsentService = Depends(get_consent_service)
):
    """
    Get current consent status for authenticated user.
    
    Returns:
    - Whether user has consented
    - Whether re-consent is needed
    - Current and latest ToS versions
    """
    try:
        status = service.check_consent_status(user_id)
        
        return ConsentStatusResponse(
            user_id=status['user_id'],
            has_consented=status['has_consented'],
            needs_reconsent=status['needs_reconsent'],
            current_version=status.get('current_version'),
            latest_version=status.get('latest_version', CURRENT_TOS_VERSION),
            consent_timestamp=status.get('consent_timestamp')
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Consent status check failed: {str(e)}")


@router.get("/consent-history", response_model=ConsentHistoryResponse)
async def get_consent_history(
    limit: int = 10,
    user_id: UUID = Depends(get_current_user_id),
    service: ConsentService = Depends(get_consent_service)
):
    """
    Get consent history for authenticated user.
    
    Returns all ToS acceptances (initial + re-acceptances) with timestamps.
    Useful for audit trail and compliance verification.
    """
    try:
        if limit > 100:
            limit = 100
        
        entries = service.get_consent_history(user_id, limit=limit)
        
        history_entries = [
            ConsentHistoryEntry(
                id=entry['id'],
                tos_version=entry['tos_version'],
                consent_timestamp=entry['consent_timestamp'],
                consent_method=entry['consent_method'],
                ip_address=entry['ip_address'],
                user_agent=entry['user_agent']
            )
            for entry in entries
        ]
        
        return ConsentHistoryResponse(
            user_id=str(user_id),
            count=len(history_entries),
            entries=history_entries
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Consent history retrieval failed: {str(e)}")


@router.get("/terms/{version}", response_model=ToSVersionInfo)
async def get_tos_version(version: str = CURRENT_TOS_VERSION):
    """
    Get information about a specific ToS version.
    
    Args:
        version: ToS version (defaults to current)
    
    Returns:
        ToS version information (URL, publication date, etc.)
    """
    from core.config.legal_config import get_version_info, TOS_VERSION_HISTORY
    
    version_info = get_version_info(version)
    
    if not version_info:
        # Return default for current version even if not in history
        if version == CURRENT_TOS_VERSION:
            return ToSVersionInfo(
                version=CURRENT_TOS_VERSION,
                is_current=True,
                published_at="2026-02-09T00:00:00Z",
                requires_reconsent=False,
                url=get_tos_url(CURRENT_TOS_VERSION)
            )
        raise HTTPException(status_code=404, detail=f"ToS version {version} not found")
    
    return ToSVersionInfo(
        version=version_info['version'],
        is_current=version_info['version'] == CURRENT_TOS_VERSION,
        published_at=version_info['published_at'],
        requires_reconsent=version_info['requires_reconsent'],
        url=version_info['url']
    )


@router.get("/terms", response_model=List[ToSVersionInfo])
async def list_tos_versions():
    """
    List all available ToS versions.
    
    Returns list of all published ToS versions with metadata.
    """
    from core.config.legal_config import TOS_VERSION_HISTORY
    
    versions = [
        ToSVersionInfo(
            version=v['version'],
            is_current=v['version'] == CURRENT_TOS_VERSION,
            published_at=v['published_at'],
            requires_reconsent=v['requires_reconsent'],
            url=v['url']
        )
        for v in TOS_VERSION_HISTORY
    ]
    
    return versions

"""
Legal Consent Configuration

Terms of Service versioning and consent policy configuration.
Part of Track 8 Phase 8.2 - Legal Consent System.
"""

from typing import List, Dict, Any
from datetime import datetime


# ============================================================================
# ToS VERSIONING
# ============================================================================

# Current Terms of Service version (semantic versioning)
CURRENT_TOS_VERSION = "1.0.0"

# Versions that require re-consent from users
# MAJOR version changes require re-consent (material changes to user rights)
TOS_REQUIRES_RECONSENT = [
    "2.0.0",  # Example: Future major update
    "3.0.0",  # Example: Future major update
]

# ToS version history (for reference and audit trail)
TOS_VERSION_HISTORY = [
    {
        "version": "1.0.0",
        "published_at": "2026-02-09T00:00:00Z",
        "requires_reconsent": False,  # Initial version
        "changes": "Initial Terms of Service",
        "url": "/legal/terms/1.0.0"
    },
    # Future versions will be added here
]


# ============================================================================
# CONSENT POLICY
# ============================================================================

# IP address retention policy (GDPR compliant)
IP_RETENTION_DAYS = 90  # Store full IP for 90 days
IP_ANONYMIZATION_ENABLED = True  # Anonymize IPs after retention period

# Legal data retention (for compliance)
LEGAL_RECORD_RETENTION_YEARS = 7  # 7 years for legal/financial records

# GDPR grace period for user deletion
GDPR_DELETION_GRACE_PERIOD_DAYS = 30  # 30-day grace period before permanent purge


# ============================================================================
# DEVICE INFO COLLECTION
# ============================================================================

# Device info fields to collect (simple, non-invasive)
DEVICE_INFO_FIELDS = [
    "user_agent",
    "platform",
    "platform_version",
    "app_version",
    "device_model",  # Optional - from React Native
    "timezone",
    "language"
]

# Fields to NEVER collect (privacy violation)
DEVICE_INFO_BLACKLIST = [
    "canvas_fingerprint",
    "webgl_fingerprint",
    "advertising_id",
    "idfa",
    "gaid",
    "screen_resolution",
    "battery_level",
    "geolocation"
]


# ============================================================================
# CONSENT ENFORCEMENT
# ============================================================================

# Endpoints that don't require ToS consent (public access)
TOS_EXEMPT_ENDPOINTS = [
    "/health",
    "/legal/terms",
    "/legal/privacy",
    "/auth/signup",
    "/auth/login",
    "/auth/accept-tos",  # Must allow re-consent endpoint
]

# Grace period for ToS updates (None = immediate enforcement)
TOS_GRACE_PERIOD_DAYS = None  # Immediate block if outdated


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def get_tos_url(version: str = None) -> str:
    """
    Get URL for Terms of Service document.
    
    Args:
        version: ToS version (defaults to current version)
    
    Returns:
        URL to ToS document
    """
    version = version or CURRENT_TOS_VERSION
    return f"/legal/terms/{version}"


def requires_reconsent(user_version: str, current_version: str = None) -> bool:
    """
    Check if user needs to re-accept ToS.
    
    Args:
        user_version: User's accepted ToS version
        current_version: Current ToS version (defaults to CURRENT_TOS_VERSION)
    
    Returns:
        True if re-consent required, False otherwise
    """
    current_version = current_version or CURRENT_TOS_VERSION
    
    # Already on current version
    if user_version == current_version:
        return False
    
    # Check if any major version changes occurred
    # For now, simple check against RECONSENT list
    # TODO: Implement proper semantic version comparison
    return current_version in TOS_REQUIRES_RECONSENT


def get_version_info(version: str) -> Dict[str, Any]:
    """
    Get information about a specific ToS version.
    
    Args:
        version: ToS version string
    
    Returns:
        Version information dict or None if not found
    """
    for v in TOS_VERSION_HISTORY:
        if v["version"] == version:
            return v
    return None


def validate_device_info(device_info: Dict[str, Any]) -> Dict[str, Any]:
    """
    Validate and sanitize device info.
    
    Removes blacklisted fields and ensures only allowed fields are collected.
    
    Args:
        device_info: Raw device info dict
    
    Returns:
        Sanitized device info dict
    """
    sanitized = {}
    
    for field in DEVICE_INFO_FIELDS:
        if field in device_info:
            sanitized[field] = device_info[field]
    
    # Ensure no blacklisted fields
    for blacklisted in DEVICE_INFO_BLACKLIST:
        if blacklisted in sanitized:
            del sanitized[blacklisted]
    
    return sanitized

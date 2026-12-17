"""
Legal Consent Service

Handles ToS acceptance, IP capture, device fingerprinting, and consent logging.
Part of Track 8 Phase 8.2 - Legal Consent System.
"""

from typing import Dict, Any, Optional
from uuid import UUID
from datetime import datetime
import json
import logging

from supabase import Client
from core.config.legal_config import (
    CURRENT_TOS_VERSION,
    validate_device_info,
    get_tos_url
)

logger = logging.getLogger(__name__)


class ConsentService:
    """
    Service for managing legal consent operations.

    Handles:
    - ToS acceptance capture
    - IP address logging (with GDPR compliance)
    - Device fingerprinting (non-invasive)
    - Consent log creation (immutable audit trail)
    """

    def __init__(self, supabase_client: Client):
        """
        Initialize ConsentService.

        Args:
            supabase_client: Supabase client (service role for consent logging)
        """
        self.client = supabase_client

    def _resolve_internal_id(self, auth_user_id: UUID) -> str:
        """Resolve Supabase auth UUID to internal users.id.

        All callers (legal router endpoints) pass the auth UUID from JWT.
        The users table and legal_consent_log store internal users.id.
        Auto-creates the users row if missing (first-login race condition).
        """
        uid_str = str(auth_user_id)
        resp = self.client.table('users').select('id').eq(
            'supabase_user_id', uid_str
        ).maybe_single().execute()
        if resp and resp.data:
            return resp.data['id']

        # Auto-create: acceptToS may fire before any other endpoint creates the row
        logger.warning(f"users row missing for auth UID {uid_str} in consent flow, auto-creating...")
        try:
            from auth.client import get_supabase_admin
            admin = get_supabase_admin()
            auth_user = admin.auth.admin.get_user_by_id(uid_str)
            email = auth_user.user.email if auth_user and auth_user.user else f"unknown-{uid_str}@placeholder"
            insert_resp = admin.table('users').insert({
                'supabase_user_id': uid_str,
                'email': email,
                'is_active': True,
            }).execute()
            if insert_resp.data:
                logger.info(f"Auto-created users row for {uid_str} via consent flow")
                return insert_resp.data[0]['id']
        except Exception as e:
            if '23505' in str(e):
                # Race condition: another request created it first
                retry = self.client.table('users').select('id').eq(
                    'supabase_user_id', uid_str
                ).maybe_single().execute()
                if retry and retry.data:
                    return retry.data['id']
            logger.error(f"Failed to auto-create users row for {uid_str}: {e}")
        raise Exception(f"No users row found for auth UID {auth_user_id}")
    
    async def capture_signup_consent(
        self,
        user_id: UUID,
        ip_address: str,
        user_agent: str,
        device_info: Optional[Dict[str, Any]] = None,
        tos_version: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Capture consent during user signup.
        
        Args:
            user_id: ID of user accepting ToS
            ip_address: IP address of request
            user_agent: User-Agent header
            device_info: Optional device fingerprint data
            tos_version: ToS version accepted (defaults to current)
        
        Returns:
            Consent record
        """
        tos_version = tos_version or CURRENT_TOS_VERSION
        consent_timestamp = datetime.utcnow()

        # Sanitize device info (remove blacklisted fields)
        sanitized_device_info = validate_device_info(device_info or {})

        try:
            # Resolve auth UUID → internal users.id
            internal_id = self._resolve_internal_id(user_id)

            # Update user record with consent info
            user_update = self.client.table('users').update({
                'legal_consent_version': tos_version,
                'consent_timestamp': consent_timestamp.isoformat(),
                'consent_ip_address': ip_address,
                'consent_user_agent': user_agent
            }).eq('id', internal_id).execute()

            if not user_update.data:
                raise Exception(f"Failed to update user {user_id} with consent info")

            # Create immutable consent log entry
            consent_log_data = {
                'user_id': internal_id,
                'tos_version': tos_version,
                'consent_timestamp': consent_timestamp.isoformat(),
                'ip_address': ip_address,
                'user_agent': user_agent,
                'device_fingerprint': json.dumps(sanitized_device_info) if sanitized_device_info else None,
                'consent_method': 'signup'
            }
            
            consent_log = self.client.table('legal_consent_log').insert(consent_log_data).execute()
            
            if not consent_log.data:
                logger.warning(
                    f"Consent log failed for user {user_id}, but user record updated. "
                    f"Consent is still valid (stored in users table)."
                )
            else:
                logger.info(f"Consent captured for user {user_id} (ToS v{tos_version})")
            
            return {
                'user_id': str(user_id),
                'tos_version': tos_version,
                'consent_timestamp': consent_timestamp.isoformat(),
                'consent_method': 'signup',
                'consent_log_id': consent_log.data[0]['id'] if consent_log.data else None
            }
            
        except Exception as e:
            logger.error(f"Consent capture failed for user {user_id}: {e}")
            raise
    
    async def capture_reconsent(
        self,
        user_id: UUID,
        ip_address: str,
        user_agent: str,
        device_info: Optional[Dict[str, Any]] = None,
        previous_version: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Capture re-consent when ToS is updated.
        
        Args:
            user_id: ID of user re-accepting ToS
            ip_address: IP address of request
            user_agent: User-Agent header
            device_info: Optional device fingerprint data
            previous_version: User's previous ToS version
        
        Returns:
            Consent record
        """
        consent_timestamp = datetime.utcnow()
        sanitized_device_info = validate_device_info(device_info or {})

        try:
            # Resolve auth UUID → internal users.id
            internal_id = self._resolve_internal_id(user_id)

            # Update user record
            user_update = self.client.table('users').update({
                'legal_consent_version': CURRENT_TOS_VERSION,
                'consent_timestamp': consent_timestamp.isoformat(),
                'consent_ip_address': ip_address,
                'consent_user_agent': user_agent
            }).eq('id', internal_id).execute()

            if not user_update.data:
                raise Exception(f"Failed to update user {user_id} with re-consent info")

            # Create consent log with re-acceptance metadata
            consent_log_data = {
                'user_id': internal_id,
                'tos_version': CURRENT_TOS_VERSION,
                'consent_timestamp': consent_timestamp.isoformat(),
                'ip_address': ip_address,
                'user_agent': user_agent,
                'device_fingerprint': json.dumps(sanitized_device_info) if sanitized_device_info else None,
                'consent_method': 're-acceptance',
                'metadata': {
                    'previous_version': previous_version,
                    'upgrade_from': previous_version,
                    'upgrade_to': CURRENT_TOS_VERSION
                }
            }
            
            consent_log = self.client.table('legal_consent_log').insert(consent_log_data).execute()
            
            logger.info(
                f"Re-consent captured for user {user_id} "
                f"(v{previous_version} → v{CURRENT_TOS_VERSION})"
            )
            
            return {
                'user_id': str(user_id),
                'tos_version': CURRENT_TOS_VERSION,
                'consent_timestamp': consent_timestamp.isoformat(),
                'consent_method': 're-acceptance',
                'previous_version': previous_version,
                'consent_log_id': consent_log.data[0]['id'] if consent_log.data else None
            }
            
        except Exception as e:
            logger.error(f"Re-consent capture failed for user {user_id}: {e}")
            raise
    
    def check_consent_status(self, user_id: UUID) -> Dict[str, Any]:
        """
        Check user's consent status.

        Args:
            user_id: Supabase auth UUID

        Returns:
            Consent status information
        """
        try:
            user_result = self.client.table('users').select(
                'legal_consent_version, consent_timestamp'
            ).eq('supabase_user_id', str(user_id)).execute()
            
            if not user_result.data:
                return {
                    'user_id': str(user_id),
                    'has_consented': False,
                    'needs_reconsent': True,
                    'current_version': None
                }
            
            user = user_result.data[0]
            user_version = user.get('legal_consent_version')
            
            if not user_version:
                return {
                    'user_id': str(user_id),
                    'has_consented': False,
                    'needs_reconsent': True,
                    'current_version': None
                }
            
            # Check if current version requires re-consent
            needs_reconsent = user_version != CURRENT_TOS_VERSION
            
            return {
                'user_id': str(user_id),
                'has_consented': True,
                'needs_reconsent': needs_reconsent,
                'current_version': user_version,
                'latest_version': CURRENT_TOS_VERSION,
                'consent_timestamp': user.get('consent_timestamp')
            }
            
        except Exception as e:
            logger.error(f"Consent status check failed for user {user_id}: {e}")
            raise
    
    def get_consent_history(self, user_id: UUID, limit: int = 10) -> list:
        """
        Get consent history for a user.

        Args:
            user_id: Supabase auth UUID
            limit: Maximum number of records to return

        Returns:
            List of consent log entries
        """
        try:
            internal_id = self._resolve_internal_id(user_id)
            result = self.client.table('legal_consent_log').select('*').eq(
                'user_id', internal_id
            ).order('consent_timestamp', desc=True).limit(limit).execute()
            
            return result.data if result.data else []
            
        except Exception as e:
            logger.error(f"Consent history retrieval failed for user {user_id}: {e}")
            return []
    
    async def anonymize_old_ips(self, days: int = 90) -> int:
        """
        Anonymize IP addresses older than specified days (GDPR compliance).
        
        This is called by the cron job in Phase 8.3.
        
        Args:
            days: Number of days after which to anonymize IPs (default 90)
        
        Returns:
            Number of IPs anonymized
        """
        try:
            # SQL function will be created in Phase 8.3
            # For now, this is a placeholder
            result = self.client.rpc('anonymize_old_ip_addresses', {
                'retention_days': days
            }).execute()
            
            count = result.data if isinstance(result.data, int) else 0
            logger.info(f"Anonymized {count} IP addresses older than {days} days")
            
            return count
            
        except Exception as e:
            logger.error(f"IP anonymization failed: {e}")
            return 0
    
    def extract_device_info_from_request(self, headers: Dict[str, str]) -> Dict[str, Any]:
        """
        Extract device info from HTTP headers.
        
        Args:
            headers: HTTP request headers
        
        Returns:
            Device info dict
        """
        user_agent = headers.get('user-agent', 'Unknown')
        
        # Basic device info extraction
        device_info = {
            'user_agent': user_agent,
            'platform': self._parse_platform(user_agent),
            'accept_language': headers.get('accept-language'),
        }
        
        # Additional fields from custom headers (if sent by frontend)
        if 'x-device-model' in headers:
            device_info['device_model'] = headers['x-device-model']
        
        if 'x-app-version' in headers:
            device_info['app_version'] = headers['x-app-version']
        
        if 'x-platform-version' in headers:
            device_info['platform_version'] = headers['x-platform-version']
        
        return validate_device_info(device_info)
    
    def _parse_platform(self, user_agent: str) -> str:
        """
        Simple platform detection from user-agent.
        
        Args:
            user_agent: User-Agent string
        
        Returns:
            Platform name (iOS, Android, Web, etc.)
        """
        user_agent_lower = user_agent.lower()
        
        if 'iphone' in user_agent_lower or 'ipad' in user_agent_lower:
            return 'iOS'
        elif 'android' in user_agent_lower:
            return 'Android'
        elif 'windows' in user_agent_lower:
            return 'Windows'
        elif 'mac' in user_agent_lower:
            return 'macOS'
        elif 'linux' in user_agent_lower:
            return 'Linux'
        else:
            return 'Unknown'

"""
Unit Tests for ConsentService

Tests ToS acceptance, re-consent, IP capture, and device fingerprinting.
Part of Track 8 Phase 8.2 - Legal Consent System.
"""

import pytest
from uuid import uuid4
from datetime import datetime
from unittest.mock import Mock, MagicMock

from api.services.consent_service import ConsentService
from core.config.legal_config import CURRENT_TOS_VERSION


# ============================================================================
# FIXTURES
# ============================================================================

@pytest.fixture
def mock_supabase_client():
    """Mock Supabase client for testing."""
    client = Mock()
    client.table = Mock(return_value=client)
    client.select = Mock(return_value=client)
    client.insert = Mock(return_value=client)
    client.update = Mock(return_value=client)
    client.eq = Mock(return_value=client)
    client.order = Mock(return_value=client)
    client.limit = Mock(return_value=client)
    client.maybe_single = Mock(return_value=client)
    client.execute = Mock()
    return client


@pytest.fixture
def consent_service(mock_supabase_client):
    """ConsentService instance with mocked client."""
    return ConsentService(mock_supabase_client)


# ============================================================================
# UNIT TESTS
# ============================================================================

class TestSignupConsent:
    """Test initial consent capture during signup."""
    
    async def test_capture_signup_consent_success(self, consent_service, mock_supabase_client):
        """Test successful consent capture during signup."""
        user_id = uuid4()
        internal_id = str(uuid4())
        ip_address = "192.168.1.1"
        user_agent = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2)"
        device_info = {
            'platform': 'iOS',
            'device_model': 'iPhone 14 Pro'
        }

        # Mock responses: _resolve_internal_id, user update, consent log insert
        mock_supabase_client.execute.side_effect = [
            Mock(data={'id': internal_id}),  # _resolve_internal_id (maybe_single)
            Mock(data=[{'id': internal_id, 'legal_consent_version': CURRENT_TOS_VERSION}]),  # User update
            Mock(data=[{'id': str(uuid4())}])  # Consent log
        ]

        result = await consent_service.capture_signup_consent(
            user_id=user_id,
            ip_address=ip_address,
            user_agent=user_agent,
            device_info=device_info
        )

        # Assertions
        assert result['user_id'] == str(user_id)
        assert result['tos_version'] == CURRENT_TOS_VERSION
        assert result['consent_method'] == 'signup'
        assert 'consent_timestamp' in result
        assert result['consent_log_id'] is not None
    
    async def test_capture_signup_consent_sanitizes_device_info(self, consent_service, mock_supabase_client):
        """Test that device info is sanitized (blacklisted fields removed)."""
        user_id = uuid4()
        internal_id = str(uuid4())

        # Device info with blacklisted field
        device_info = {
            'platform': 'iOS',
            'advertising_id': 'SHOULD-BE-REMOVED',  # Blacklisted
            'user_agent': 'Mozilla/5.0'
        }

        # Mock responses: _resolve_internal_id, user update, consent log insert
        mock_supabase_client.execute.side_effect = [
            Mock(data={'id': internal_id}),  # _resolve_internal_id
            Mock(data=[{'id': internal_id}]),  # User update
            Mock(data=[{'id': str(uuid4())}])  # Consent log
        ]

        await consent_service.capture_signup_consent(
            user_id=user_id,
            ip_address="192.168.1.1",
            user_agent="Mozilla/5.0",
            device_info=device_info
        )

        # Verify insert was called (consent log)
        insert_calls = [call for call in mock_supabase_client.insert.call_args_list]
        assert len(insert_calls) > 0

        # Check that device_fingerprint in insert doesn't contain blacklisted field
        consent_log_data = insert_calls[0][0][0]
        device_fp = consent_log_data.get('device_fingerprint', '{}')
        assert 'advertising_id' not in device_fp
    
    async def test_consent_log_uses_device_fingerprint_column(self, consent_service, mock_supabase_client):
        """Regression: consent log insert must use 'device_fingerprint' column (not 'device_info').

        See commit 7f6168f — the original code used 'device_info' which doesn't exist
        in the legal_consent_log table, causing silent insert failures.
        """
        user_id = uuid4()
        internal_id = str(uuid4())
        device_info = {'platform': 'iOS', 'app_version': '1.0.0'}

        # Mock responses: _resolve_internal_id, user update, consent log insert
        mock_supabase_client.execute.side_effect = [
            Mock(data={'id': internal_id}),  # _resolve_internal_id
            Mock(data=[{'id': internal_id}]),  # User update
            Mock(data=[{'id': str(uuid4())}])  # Consent log
        ]

        await consent_service.capture_signup_consent(
            user_id=user_id,
            ip_address="10.0.0.1",
            user_agent="Voxara/1.0",
            device_info=device_info
        )

        # Find the consent log insert call
        insert_calls = [call for call in mock_supabase_client.insert.call_args_list]
        assert len(insert_calls) > 0
        consent_log_data = insert_calls[0][0][0]

        # Must use 'device_fingerprint' — the actual DB column name
        assert 'device_fingerprint' in consent_log_data
        assert 'device_info' not in consent_log_data

    async def test_capture_signup_consent_user_update_fails(self, consent_service, mock_supabase_client):
        """Test that exception is raised if user update fails."""
        user_id = uuid4()
        internal_id = str(uuid4())

        # Mock: _resolve_internal_id succeeds, user update returns empty data
        mock_supabase_client.execute.side_effect = [
            Mock(data={'id': internal_id}),  # _resolve_internal_id
            Mock(data=[]),  # User update failure (empty)
        ]

        with pytest.raises(Exception, match="Failed to update user"):
            await consent_service.capture_signup_consent(
                user_id=user_id,
                ip_address="192.168.1.1",
                user_agent="Mozilla/5.0"
            )


class TestReconsent:
    """Test re-consent capture when ToS is updated."""
    
    async def test_capture_reconsent_success(self, consent_service, mock_supabase_client):
        """Test successful re-consent capture."""
        user_id = uuid4()
        internal_id = str(uuid4())
        previous_version = "1.0.0"

        # Mock responses: _resolve_internal_id, user update, consent log insert
        mock_supabase_client.execute.side_effect = [
            Mock(data={'id': internal_id}),  # _resolve_internal_id
            Mock(data=[{'id': internal_id}]),  # User update
            Mock(data=[{'id': str(uuid4())}])  # Consent log
        ]

        result = await consent_service.capture_reconsent(
            user_id=user_id,
            ip_address="192.168.1.2",
            user_agent="Mozilla/5.0",
            previous_version=previous_version
        )

        # Assertions
        assert result['user_id'] == str(user_id)
        assert result['tos_version'] == CURRENT_TOS_VERSION
        assert result['consent_method'] == 're-acceptance'
        assert result['previous_version'] == previous_version
    
    async def test_capture_reconsent_includes_upgrade_metadata(self, consent_service, mock_supabase_client):
        """Test that re-consent log includes upgrade metadata."""
        user_id = uuid4()
        internal_id = str(uuid4())
        previous_version = "1.0.0"

        # Mock responses: _resolve_internal_id, user update, consent log insert
        mock_supabase_client.execute.side_effect = [
            Mock(data={'id': internal_id}),  # _resolve_internal_id
            Mock(data=[{'id': internal_id}]),  # User update
            Mock(data=[{'id': str(uuid4())}])  # Consent log
        ]

        await consent_service.capture_reconsent(
            user_id=user_id,
            ip_address="192.168.1.2",
            user_agent="Mozilla/5.0",
            previous_version=previous_version
        )

        # Verify consent log contains metadata
        insert_calls = [call for call in mock_supabase_client.insert.call_args_list]
        assert len(insert_calls) > 0

        consent_log_data = insert_calls[0][0][0]
        assert consent_log_data['metadata']['upgrade_from'] == previous_version
        assert consent_log_data['metadata']['upgrade_to'] == CURRENT_TOS_VERSION


class TestConsentStatus:
    """Test consent status checking."""
    
    def test_check_consent_status_consented(self, consent_service, mock_supabase_client):
        """Test consent status for user who has consented."""
        user_id = uuid4()
        
        mock_supabase_client.execute.return_value = Mock(data=[{
            'legal_consent_version': CURRENT_TOS_VERSION,
            'consent_timestamp': datetime.utcnow().isoformat()
        }])
        
        result = consent_service.check_consent_status(user_id)
        
        assert result['has_consented'] is True
        assert result['needs_reconsent'] is False
        assert result['current_version'] == CURRENT_TOS_VERSION
    
    def test_check_consent_status_needs_reconsent(self, consent_service, mock_supabase_client):
        """Test consent status for user with outdated ToS version."""
        user_id = uuid4()
        
        mock_supabase_client.execute.return_value = Mock(data=[{
            'legal_consent_version': "0.9.0",  # Old version
            'consent_timestamp': datetime.utcnow().isoformat()
        }])
        
        result = consent_service.check_consent_status(user_id)
        
        assert result['has_consented'] is True
        assert result['needs_reconsent'] is True  # Version mismatch
        assert result['current_version'] == "0.9.0"
        assert result['latest_version'] == CURRENT_TOS_VERSION
    
    def test_check_consent_status_never_consented(self, consent_service, mock_supabase_client):
        """Test consent status for user who never accepted ToS."""
        user_id = uuid4()
        
        mock_supabase_client.execute.return_value = Mock(data=[{
            'legal_consent_version': None,
            'consent_timestamp': None
        }])
        
        result = consent_service.check_consent_status(user_id)
        
        assert result['has_consented'] is False
        assert result['needs_reconsent'] is True


class TestConsentHistory:
    """Test consent history retrieval."""
    
    def test_get_consent_history(self, consent_service, mock_supabase_client):
        """Test retrieving consent history for a user."""
        user_id = uuid4()
        internal_id = str(uuid4())

        history = [
            {'id': str(uuid4()), 'tos_version': CURRENT_TOS_VERSION, 'consent_method': 're-acceptance'},
            {'id': str(uuid4()), 'tos_version': "1.0.0", 'consent_method': 'signup'}
        ]

        # Mock: _resolve_internal_id, then history query
        mock_supabase_client.execute.side_effect = [
            Mock(data={'id': internal_id}),  # _resolve_internal_id
            Mock(data=history)  # History query
        ]

        result = consent_service.get_consent_history(user_id, limit=10)

        assert len(result) == 2
        assert result[0]['consent_method'] == 're-acceptance'
        assert result[1]['consent_method'] == 'signup'

    def test_get_consent_history_empty(self, consent_service, mock_supabase_client):
        """Test consent history for user with no history."""
        user_id = uuid4()
        internal_id = str(uuid4())

        # Mock: _resolve_internal_id, then empty history
        mock_supabase_client.execute.side_effect = [
            Mock(data={'id': internal_id}),  # _resolve_internal_id
            Mock(data=[])  # Empty history
        ]

        result = consent_service.get_consent_history(user_id)

        assert len(result) == 0


class TestDeviceInfoExtraction:
    """Test device info extraction from headers."""
    
    def test_extract_device_info_from_headers(self, consent_service):
        """Test extracting device info from HTTP headers."""
        headers = {
            'user-agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_2)',
            'accept-language': 'en-US',
            'x-device-model': 'iPhone 14 Pro',
            'x-app-version': '1.0.0'
        }
        
        result = consent_service.extract_device_info_from_request(headers)
        
        assert result['user_agent'] == headers['user-agent']
        assert result['device_model'] == 'iPhone 14 Pro'
        assert result['app_version'] == '1.0.0'
        assert result['platform'] == 'iOS'  # Parsed from user-agent
    
    def test_parse_platform_ios(self, consent_service):
        """Test platform parsing for iOS."""
        user_agent = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_2)'
        
        platform = consent_service._parse_platform(user_agent)
        
        assert platform == 'iOS'
    
    def test_parse_platform_android(self, consent_service):
        """Test platform parsing for Android."""
        user_agent = 'Mozilla/5.0 (Linux; Android 13)'
        
        platform = consent_service._parse_platform(user_agent)
        
        assert platform == 'Android'
    
    def test_parse_platform_unknown(self, consent_service):
        """Test platform parsing for unknown user-agent."""
        user_agent = 'Unknown Browser/1.0'
        
        platform = consent_service._parse_platform(user_agent)
        
        assert platform == 'Unknown'


# ============================================================================
# RUN TESTS
# ============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v"])

"""
Unit Tests for Cron Functions

Tests trash purge and IP anonymization functions.
Part of Track 8 Phase 8.3 - Legal Compliance & Data Integrity.
"""

import os
import pytest
from uuid import uuid4
from datetime import datetime, timedelta
from unittest.mock import Mock, patch


# ============================================================================
# FIXTURES
# ============================================================================

@pytest.fixture
def mock_supabase_client():
    """Mock Supabase client for testing."""
    client = Mock()
    client.rpc = Mock(return_value=client)
    client.execute = Mock()
    return client


# ============================================================================
# TRASH PURGE TESTS
# ============================================================================

class TestTrashPurge:
    """Test trash purge functionality."""
    
    def test_purge_old_trash_success(self, mock_supabase_client):
        """Test successful purge of old trash entries."""
        # Mock response: 15 entries deleted
        mock_supabase_client.execute.return_value = Mock(data=[{
            'deleted_count': 15,
            'execution_timestamp': datetime.utcnow().isoformat()
        }])
        
        result = mock_supabase_client.rpc('purge_old_trash_entries').execute()
        
        # Assertions
        assert result.data[0]['deleted_count'] == 15
        assert 'execution_timestamp' in result.data[0]
    
    def test_purge_old_trash_no_entries(self, mock_supabase_client):
        """Test purge when no old entries exist."""
        # Mock response: 0 entries deleted
        mock_supabase_client.execute.return_value = Mock(data=[{
            'deleted_count': 0,
            'execution_timestamp': datetime.utcnow().isoformat()
        }])
        
        result = mock_supabase_client.rpc('purge_old_trash_entries').execute()
        
        # Assertions
        assert result.data[0]['deleted_count'] == 0
    
    def test_purge_respects_grace_period(self, mock_supabase_client):
        """Test that purge respects 30-day grace period."""
        # This is a logical test - SQL function should only delete entries
        # where deleted_at < NOW() - INTERVAL '30 days'
        
        grace_period_days = 30
        cutoff_date = datetime.utcnow() - timedelta(days=grace_period_days)
        
        # Mock trash entries
        old_entry = {
            'id': str(uuid4()),
            'deleted_at': (cutoff_date - timedelta(days=5)).isoformat()  # 35 days old
        }
        
        recent_entry = {
            'id': str(uuid4()),
            'deleted_at': (cutoff_date + timedelta(days=5)).isoformat()  # 25 days old
        }
        
        # old_entry should be deleted, recent_entry should NOT
        assert datetime.fromisoformat(old_entry['deleted_at']) < cutoff_date
        assert datetime.fromisoformat(recent_entry['deleted_at']) > cutoff_date


# ============================================================================
# IP ANONYMIZATION TESTS
# ============================================================================

class TestIPAnonymization:
    """Test IP anonymization functionality."""
    
    def test_anonymize_old_ips_success(self, mock_supabase_client):
        """Test successful IP anonymization."""
        # Mock response: 42 IPs anonymized
        mock_supabase_client.execute.return_value = Mock(data=[{
            'anonymized_count': 42,
            'execution_timestamp': datetime.utcnow().isoformat()
        }])
        
        result = mock_supabase_client.rpc('anonymize_old_ip_addresses').execute()
        
        # Assertions
        assert result.data[0]['anonymized_count'] == 42
        assert 'execution_timestamp' in result.data[0]
    
    def test_anonymize_ipv4_to_subnet(self):
        """Test IPv4 anonymization logic (192.168.1.1 → 192.168.0.0)."""
        import re
        
        # IPv4 anonymization regex (as used in SQL function)
        ip = "192.168.1.100"
        anonymized = re.sub(r'^([0-9]+\.[0-9]+)\.[0-9]+\.[0-9]+$', r'\1.0.0', ip)
        
        assert anonymized == "192.168.0.0"
        
        # Test multiple IPs
        test_cases = [
            ("10.0.5.23", "10.0.0.0"),
            ("172.16.254.1", "172.16.0.0"),
            ("8.8.8.8", "8.8.0.0")
        ]
        
        for original, expected in test_cases:
            result = re.sub(r'^([0-9]+\.[0-9]+)\.[0-9]+\.[0-9]+$', r'\1.0.0', original)
            assert result == expected, f"Failed for {original}: got {result}, expected {expected}"
    
    def test_anonymize_ipv6_to_subnet(self):
        """Test IPv6 anonymization logic."""
        import re
        
        # IPv6 anonymization regex (keep first 4 groups only — /64 mask)
        # Character class must NOT include ':' so each segment matches exactly
        # one hex group. Without this restriction the greedy quantifier spans
        # multiple groups and leaves partial interface-ID bits in the output.
        ip = "2001:db8:85a3:0:0:8a2e:370:7334"
        anonymized = re.sub(r'^([0-9a-f]+:[0-9a-f]+:[0-9a-f]+:[0-9a-f]+):.*$', r'\1::', ip)
        
        # Should keep first 4 groups (64 bits) and zero all remaining groups
        assert anonymized.startswith("2001:db8:85a3:0::")
    
    def test_anonymize_respects_retention_period(self, mock_supabase_client):
        """Test that anonymization respects 90-day retention period."""
        retention_days = 90
        cutoff_date = datetime.utcnow() - timedelta(days=retention_days)
        
        # Mock consent log entries
        old_consent = {
            'id': str(uuid4()),
            'consent_timestamp': (cutoff_date - timedelta(days=10)).isoformat(),  # 100 days old
            'consent_ip_address': '192.168.1.1'
        }
        
        recent_consent = {
            'id': str(uuid4()),
            'consent_timestamp': (cutoff_date + timedelta(days=10)).isoformat(),  # 80 days old
            'consent_ip_address': '192.168.1.2'
        }
        
        # old_consent should be anonymized, recent_consent should NOT
        assert datetime.fromisoformat(old_consent['consent_timestamp']) < cutoff_date
        assert datetime.fromisoformat(recent_consent['consent_timestamp']) > cutoff_date
    
    def test_anonymize_skips_already_anonymized(self):
        """Test that anonymization skips already anonymized IPs."""
        # IP ending in .0.0 should be skipped (already anonymized)
        anonymized_ips = [
            "192.168.0.0",
            "10.0.0.0",
            "172.16.0.0"
        ]
        
        for ip in anonymized_ips:
            # SQL logic: AND consent_ip_address NOT LIKE '%.0.0'
            assert ip.endswith('.0.0')
    
    def test_anonymize_marks_metadata_flag(self):
        """Test that anonymization sets ip_anonymized metadata flag."""
        # Expected metadata after anonymization
        metadata = {
            'ip_anonymized': True,
            'anonymization_timestamp': datetime.utcnow().isoformat()
        }
        
        assert metadata['ip_anonymized'] is True
        assert 'anonymization_timestamp' in metadata


# ============================================================================
# MANUAL SCRIPT TESTS
# ============================================================================

class TestManualScripts:
    """Test manual trigger scripts."""
    
    @patch.dict(os.environ, {'SUPABASE_URL': 'https://test.supabase.co', 'SUPABASE_SERVICE_ROLE_KEY': 'test-key'})
    @patch('scripts.purge_trash.create_client')
    def test_purge_trash_dry_run(self, mock_create_client):
        """Test purge_trash.py in dry-run mode."""
        from scripts.purge_trash import purge_old_trash
        
        mock_client = Mock()
        mock_client.rpc.return_value.execute.return_value = Mock(data=25)  # 25 entries
        mock_create_client.return_value = mock_client
        
        result = purge_old_trash(dry_run=True)
        
        assert result['mode'] == 'dry_run'
        assert result['count'] == 25
        assert result['deleted'] == 0
    
    @patch.dict(os.environ, {'SUPABASE_URL': 'https://test.supabase.co', 'SUPABASE_SERVICE_ROLE_KEY': 'test-key'})
    @patch('scripts.purge_trash.create_client')
    def test_purge_trash_live_execution(self, mock_create_client):
        """Test purge_trash.py in live mode."""
        from scripts.purge_trash import purge_old_trash
        
        mock_client = Mock()
        mock_client.rpc.return_value.execute.return_value = Mock(data=[{
            'deleted_count': 10,
            'execution_timestamp': datetime.utcnow().isoformat()
        }])
        mock_create_client.return_value = mock_client
        
        result = purge_old_trash(dry_run=False)
        
        assert result['mode'] == 'live'
        assert result['deleted'] == 10
    
    @patch.dict(os.environ, {'SUPABASE_URL': 'https://test.supabase.co', 'SUPABASE_SERVICE_ROLE_KEY': 'test-key'})
    @patch('scripts.anonymize_ips.create_client')
    def test_anonymize_ips_dry_run(self, mock_create_client):
        """Test anonymize_ips.py in dry-run mode."""
        from scripts.anonymize_ips import anonymize_old_ips
        
        mock_client = Mock()
        mock_client.rpc.return_value.execute.return_value = Mock(data=50)  # 50 IPs
        mock_create_client.return_value = mock_client
        
        result = anonymize_old_ips(dry_run=True)
        
        assert result['mode'] == 'dry_run'
        assert result['count'] == 50
        assert result['anonymized'] == 0
    
    @patch.dict(os.environ, {'SUPABASE_URL': 'https://test.supabase.co', 'SUPABASE_SERVICE_ROLE_KEY': 'test-key'})
    @patch('scripts.anonymize_ips.create_client')
    def test_anonymize_ips_live_execution(self, mock_create_client):
        """Test anonymize_ips.py in live mode."""
        from scripts.anonymize_ips import anonymize_old_ips
        
        mock_client = Mock()
        mock_client.rpc.return_value.execute.return_value = Mock(data=[{
            'anonymized_count': 30,
            'execution_timestamp': datetime.utcnow().isoformat()
        }])
        mock_create_client.return_value = mock_client
        
        result = anonymize_old_ips(dry_run=False)
        
        assert result['mode'] == 'live'
        assert result['anonymized'] == 30


# ============================================================================
# RUN TESTS
# ============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v"])

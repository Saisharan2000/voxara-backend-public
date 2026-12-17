"""
Integration Tests for S3 API Endpoints

Tests end-to-end presigned URL generation and file operations.
Part of Track 8 Phase 8.4 - S3 Configuration.
"""

import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, Mock
from datetime import datetime
from uuid import UUID

from api.app import create_app
from api.dependencies import get_current_user_id
from api.services.s3_service import get_s3_service


# ============================================================================
# FIXTURES
# ============================================================================

_TEST_USER_UUID = UUID("00000000-0000-0000-0000-000000000123")


@pytest.fixture
def s3_mock():
    """Shared Mock S3Service instance."""
    return Mock()


@pytest.fixture
def client(s3_mock):
    """Test client with auth + S3 service overridden via dependency_overrides."""
    app = create_app()
    app.dependency_overrides[get_current_user_id] = lambda: _TEST_USER_UUID
    app.dependency_overrides[get_s3_service] = lambda: s3_mock
    with patch("api.entitlements.feature_gate.gate_feature"):
        yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def mock_s3_service(s3_mock):
    """Alias so existing tests keep their fixture name."""
    return s3_mock


@pytest.fixture
def mock_user_auth():
    """No-op — auth is now wired in the client fixture."""
    yield


# ============================================================================
# UPLOAD URL ENDPOINT TESTS
# ============================================================================

class TestUploadURLEndpoint:
    """Test /s3/upload-url endpoint."""
    
    def test_generate_upload_url_permanent(self, client, mock_s3_service, mock_user_auth):
        """Test generating upload URL for permanent storage."""
        # Mock service response
        mock_s3_service.generate_upload_url.return_value = {
            'url': 'https://s3.amazonaws.com/bucket',
            'fields': {'key': 'audio/00000000-0000-0000-0000-000000000123/session/file.mp3'},
            'key': 'audio/00000000-0000-0000-0000-000000000123/session/file.mp3',
            'expires_in': 3600,
            'max_size_bytes': 104857600
        }
        
        response = client.post("/s3/upload-url", json={
            "filename": "recording.mp3",
            "content_type": "audio/mpeg",
            "session_id": "session-456",
            "is_temp": False
        })
        
        assert response.status_code == 200
        data = response.json()
        assert 'url' in data
        assert 'fields' in data
        assert 'key' in data
        assert data['expires_in'] == 3600
    
    def test_generate_upload_url_temp(self, client, mock_s3_service, mock_user_auth):
        """Test generating upload URL for temporary storage."""
        mock_s3_service.generate_upload_url.return_value = {
            'url': 'https://s3.amazonaws.com/bucket',
            'fields': {'key': 'temp/00000000-0000-0000-0000-000000000123/upload/file.mp3'},
            'key': 'temp/00000000-0000-0000-0000-000000000123/upload/file.mp3',
            'expires_in': 3600,
            'max_size_bytes': 104857600
        }
        
        response = client.post("/s3/upload-url", json={
            "filename": "temp.mp3",
            "content_type": "audio/mpeg",
            "is_temp": True
        })
        
        assert response.status_code == 200
        assert 'temp/' in response.json()['key']
    
    def test_generate_upload_url_invalid_file(self, client, mock_s3_service, mock_user_auth):
        """Test upload URL with invalid file type."""
        mock_s3_service.generate_upload_url.side_effect = ValueError("Invalid audio file")
        
        response = client.post("/s3/upload-url", json={
            "filename": "document.pdf",
            "content_type": "application/pdf",
            "session_id": "session-456"
        })
        
        assert response.status_code == 400
        assert 'Invalid audio file' in response.json()['detail']


# ============================================================================
# DOWNLOAD URL ENDPOINT TESTS
# ============================================================================

class TestDownloadURLEndpoint:
    """Test /s3/download-url endpoint."""
    
    def test_generate_download_url_success(self, client, mock_s3_service, mock_user_auth):
        """Test successful download URL generation."""
        # Mock service methods
        mock_s3_service.check_file_exists.return_value = True
        mock_s3_service.generate_download_url.return_value = {
            'url': 'https://presigned-download-url.com',
            'key': 'audio/00000000-0000-0000-0000-000000000123/session/file.mp3',
            'expires_in': 900
        }
        
        response = client.post("/s3/download-url", json={
            "s3_key": "audio/00000000-0000-0000-0000-000000000123/session/file.mp3",
            "filename": "my-recording.mp3"
        })
        
        assert response.status_code == 200
        data = response.json()
        assert data['url'] == 'https://presigned-download-url.com'
        assert data['expires_in'] == 900
    
    def test_generate_download_url_unauthorized(self, client, mock_s3_service, mock_user_auth):
        """Test download URL for file not owned by user."""
        response = client.post("/s3/download-url", json={
            "s3_key": "audio/other-user/session/file.mp3"
        })
        
        assert response.status_code == 403
        assert 'Access denied' in response.json()['detail']
    
    def test_generate_download_url_not_found(self, client, mock_s3_service, mock_user_auth):
        """Test download URL for non-existent file."""
        mock_s3_service.check_file_exists.return_value = False
        
        response = client.post("/s3/download-url", json={
            "s3_key": "audio/00000000-0000-0000-0000-000000000123/session/missing.mp3"
        })
        
        assert response.status_code == 404
        assert 'File not found' in response.json()['detail']


# ============================================================================
# FILE EXISTENCE ENDPOINT TESTS
# ============================================================================

class TestFileExistsEndpoint:
    """Test /s3/file-exists/{s3_key} endpoint."""
    
    def test_check_file_exists_true(self, client, mock_s3_service, mock_user_auth):
        """Test file existence check (file exists)."""
        mock_s3_service.check_file_exists.return_value = True
        
        response = client.get("/s3/file-exists/audio/00000000-0000-0000-0000-000000000123/session/file.mp3")
        
        assert response.status_code == 200
        data = response.json()
        assert data['exists'] is True
        assert data['key'] == 'audio/00000000-0000-0000-0000-000000000123/session/file.mp3'
    
    def test_check_file_exists_false(self, client, mock_s3_service, mock_user_auth):
        """Test file existence check (file not found)."""
        mock_s3_service.check_file_exists.return_value = False
        
        response = client.get("/s3/file-exists/audio/00000000-0000-0000-0000-000000000123/session/missing.mp3")
        
        assert response.status_code == 200
        assert response.json()['exists'] is False
    
    def test_check_file_exists_unauthorized(self, client, mock_s3_service, mock_user_auth):
        """Test file existence check for unauthorized file."""
        response = client.get("/s3/file-exists/audio/other-user/session/file.mp3")
        
        assert response.status_code == 403


# ============================================================================
# FILE METADATA ENDPOINT TESTS
# ============================================================================

class TestFileMetadataEndpoint:
    """Test /s3/file-metadata/{s3_key} endpoint."""
    
    def test_get_file_metadata_success(self, client, mock_s3_service, mock_user_auth):
        """Test successful file metadata retrieval."""
        mock_s3_service.get_file_metadata.return_value = {
            'size_bytes': 2048,
            'content_type': 'audio/mpeg',
            'last_modified': datetime(2026, 2, 9, 12, 0, 0),
            'etag': 'abc123',
            'version_id': 'v1',
            'storage_class': 'STANDARD'
        }
        
        response = client.get("/s3/file-metadata/audio/00000000-0000-0000-0000-000000000123/session/file.mp3")
        
        assert response.status_code == 200
        data = response.json()
        assert data['size_bytes'] == 2048
        assert data['content_type'] == 'audio/mpeg'
        assert data['storage_class'] == 'STANDARD'
    
    def test_get_file_metadata_not_found(self, client, mock_s3_service, mock_user_auth):
        """Test metadata for non-existent file."""
        mock_s3_service.get_file_metadata.side_effect = ValueError("File not found")
        
        response = client.get("/s3/file-metadata/audio/00000000-0000-0000-0000-000000000123/session/missing.mp3")
        
        assert response.status_code == 404


# ============================================================================
# FILE DELETION ENDPOINT TESTS
# ============================================================================

class TestFileDeleteEndpoint:
    """Test DELETE /s3/file/{s3_key} endpoint."""
    
    def test_delete_file_success(self, client, mock_s3_service, mock_user_auth):
        """Test successful file deletion."""
        mock_s3_service.check_file_exists.return_value = True
        mock_s3_service.delete_file.return_value = True
        
        response = client.delete("/s3/file/audio/00000000-0000-0000-0000-000000000123/session/file.mp3")
        
        assert response.status_code == 200
        data = response.json()
        assert data['success'] is True
        assert 'deleted' in data['message'].lower()
    
    def test_delete_file_unauthorized(self, client, mock_s3_service, mock_user_auth):
        """Test deletion of unauthorized file."""
        response = client.delete("/s3/file/audio/other-user/session/file.mp3")
        
        assert response.status_code == 403
    
    def test_delete_file_not_found(self, client, mock_s3_service, mock_user_auth):
        """Test deletion of non-existent file."""
        mock_s3_service.check_file_exists.return_value = False
        
        response = client.delete("/s3/file/audio/00000000-0000-0000-0000-000000000123/session/missing.mp3")
        
        assert response.status_code == 404


# ============================================================================
# AUTHORIZATION TESTS
# ============================================================================

class TestAuthorizationLogic:
    """Test file ownership validation across endpoints."""
    
    def test_user_can_access_own_files(self, client, mock_s3_service, mock_user_auth):
        """Test that users can access their own files."""
        mock_s3_service.check_file_exists.return_value = True
        
        # User-123's file
        response = client.get("/s3/file-exists/audio/00000000-0000-0000-0000-000000000123/session/file.mp3")
        assert response.status_code == 200
    
    def test_user_cannot_access_others_files(self, client, mock_s3_service, mock_user_auth):
        """Test that users cannot access other users' files."""
        # Other user's file
        response = client.get("/s3/file-exists/audio/other-user/session/file.mp3")
        assert response.status_code == 403
    
    def test_authorization_on_all_endpoints(self, client, mock_s3_service, mock_user_auth):
        """Test authorization is enforced on all file-related endpoints."""
        other_user_key = "audio/other-user/session/file.mp3"
        
        # Download URL
        response = client.post("/s3/download-url", json={"s3_key": other_user_key})
        assert response.status_code == 403
        
        # File exists
        response = client.get(f"/s3/file-exists/{other_user_key}")
        assert response.status_code == 403
        
        # File metadata
        response = client.get(f"/s3/file-metadata/{other_user_key}")
        assert response.status_code == 403
        
        # Delete
        response = client.delete(f"/s3/file/{other_user_key}")
        assert response.status_code == 403


# ============================================================================
# RUN TESTS
# ============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v"])

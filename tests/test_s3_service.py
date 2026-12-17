"""
Unit Tests for S3 Service

Tests presigned URL generation, file operations, and validation.
Part of Track 8 Phase 8.4 - S3 Configuration.
"""

import pytest
import os
from unittest.mock import Mock, patch, MagicMock
from datetime import datetime, timedelta
from botocore.exceptions import ClientError, NoCredentialsError

from api.services.s3_service import S3Service
from core.config.s3_config import (
    get_audio_key,
    get_temp_audio_key,
    validate_audio_file,
    PRESIGNED_URL_EXPIRATION,
    MAX_UPLOAD_SIZE_BYTES,
)


# ============================================================================
# FIXTURES
# ============================================================================

@pytest.fixture
def mock_s3_client():
    """Mock boto3 S3 client."""
    return Mock()


@pytest.fixture
def s3_service(mock_s3_client):
    """S3Service with mocked client."""
    with patch('api.services.s3_service.boto3.client', return_value=mock_s3_client):
        service = S3Service()
        service.s3_client = mock_s3_client
        return service


# ============================================================================
# CONFIGURATION TESTS
# ============================================================================

class TestS3Configuration:
    """Test S3 configuration helpers."""
    
    def test_get_audio_key(self):
        """Test audio key generation."""
        user_id = "user-123"
        session_id = "session-456"
        filename = "audio.mp3"
        
        key = get_audio_key(user_id, session_id, filename)
        
        assert key == "audio/user-123/session-456/audio.mp3"
    
    def test_get_temp_audio_key(self):
        """Test temporary audio key generation."""
        user_id = "user-123"
        upload_id = "upload-789"
        filename = "temp.mp3"
        
        key = get_temp_audio_key(user_id, upload_id, filename)
        
        assert key == "temp/user-123/upload-789/temp.mp3"
    
    def test_validate_audio_file_valid_extension(self):
        """Test audio file validation with valid extension."""
        assert validate_audio_file("recording.mp3") is True
        assert validate_audio_file("recording.wav") is True
        assert validate_audio_file("recording.m4a") is True
    
    def test_validate_audio_file_invalid_extension(self):
        """Test audio file validation with invalid extension."""
        assert validate_audio_file("document.pdf") is False
        assert validate_audio_file("image.jpg") is False
    
    def test_validate_audio_file_with_content_type(self):
        """Test audio file validation with content type."""
        assert validate_audio_file("audio.mp3", "audio/mpeg") is True
        assert validate_audio_file("audio.mp3", "application/pdf") is False


# ============================================================================
# UPLOAD URL TESTS
# ============================================================================

class TestGenerateUploadURL:
    """Test presigned upload URL generation."""
    
    def test_generate_upload_url_success(self, s3_service, mock_s3_client):
        """Test successful upload URL generation."""
        # Mock response
        mock_s3_client.generate_presigned_post.return_value = {
            'url': 'https://bucket.s3.amazonaws.com/',
            'fields': {'key': 'audio/user/session/file.mp3'}
        }
        
        result = s3_service.generate_upload_url(
            user_id="user-123",
            filename="audio.mp3",
            content_type="audio/mpeg",
            session_id="session-456"
        )
        
        assert 'url' in result
        assert 'fields' in result
        assert 'key' in result
        assert result['expires_in'] == int(PRESIGNED_URL_EXPIRATION['upload'].total_seconds())
    
    def test_generate_upload_url_temp(self, s3_service, mock_s3_client):
        """Test temporary upload URL generation."""
        mock_s3_client.generate_presigned_post.return_value = {
            'url': 'https://bucket.s3.amazonaws.com/',
            'fields': {}
        }
        
        result = s3_service.generate_upload_url(
            user_id="user-123",
            filename="temp.mp3",
            content_type="audio/mpeg",
            is_temp=True
        )
        
        assert 'temp/' in result['key']
    
    def test_generate_upload_url_invalid_file(self, s3_service):
        """Test upload URL with invalid file type."""
        with pytest.raises(ValueError, match="Invalid audio file"):
            s3_service.generate_upload_url(
                user_id="user-123",
                filename="document.pdf",
                content_type="application/pdf"
            )
    
    def test_generate_upload_url_missing_session_id(self, s3_service):
        """Test upload URL without session_id for permanent upload."""
        with pytest.raises(ValueError, match="session_id required"):
            s3_service.generate_upload_url(
                user_id="user-123",
                filename="audio.mp3",
                content_type="audio/mpeg",
                is_temp=False
            )


# ============================================================================
# DOWNLOAD URL TESTS
# ============================================================================

class TestGenerateDownloadURL:
    """Test presigned download URL generation."""
    
    def test_generate_download_url_success(self, s3_service, mock_s3_client):
        """Test successful download URL generation."""
        mock_s3_client.generate_presigned_url.return_value = "https://presigned-url.com"
        
        result = s3_service.generate_download_url(
            s3_key="audio/user/session/file.mp3"
        )
        
        assert result['url'] == "https://presigned-url.com"
        assert result['key'] == "audio/user/session/file.mp3"
        assert result['expires_in'] == int(PRESIGNED_URL_EXPIRATION['download'].total_seconds())
    
    def test_generate_download_url_with_filename(self, s3_service, mock_s3_client):
        """Test download URL with custom filename."""
        mock_s3_client.generate_presigned_url.return_value = "https://presigned-url.com"
        
        result = s3_service.generate_download_url(
            s3_key="audio/user/session/file.mp3",
            filename="my-recording.mp3"
        )
        
        # Verify content-disposition was set
        call_args = mock_s3_client.generate_presigned_url.call_args
        assert 'ResponseContentDisposition' in call_args[1]['Params']
    
    def test_generate_download_url_empty_key(self, s3_service):
        """Test download URL with empty key."""
        with pytest.raises(ValueError, match="s3_key is required"):
            s3_service.generate_download_url(s3_key="")


# ============================================================================
# FILE OPERATION TESTS
# ============================================================================

class TestFileOperations:
    """Test file existence, deletion, and copying."""
    
    def test_check_file_exists_true(self, s3_service, mock_s3_client):
        """Test file existence check (file exists)."""
        mock_s3_client.head_object.return_value = {'ContentLength': 1024}
        
        exists = s3_service.check_file_exists("audio/user/session/file.mp3")
        
        assert exists is True
    
    def test_check_file_exists_false(self, s3_service, mock_s3_client):
        """Test file existence check (file not found)."""
        mock_s3_client.head_object.side_effect = ClientError(
            {'Error': {'Code': '404'}}, 'HeadObject'
        )
        
        exists = s3_service.check_file_exists("audio/user/session/missing.mp3")
        
        assert exists is False
    
    def test_delete_file_success(self, s3_service, mock_s3_client):
        """Test successful file deletion."""
        result = s3_service.delete_file("audio/user/session/file.mp3")
        
        assert result is True
        mock_s3_client.delete_object.assert_called_once()
    
    def test_copy_file_success(self, s3_service, mock_s3_client):
        """Test successful file copy."""
        result = s3_service.copy_file(
            source_key="temp/user/upload/file.mp3",
            dest_key="audio/user/session/file.mp3"
        )
        
        assert result is True
        mock_s3_client.copy_object.assert_called_once()
    
    def test_get_file_metadata_success(self, s3_service, mock_s3_client):
        """Test getting file metadata."""
        mock_s3_client.head_object.return_value = {
            'ContentLength': 2048,
            'ContentType': 'audio/mpeg',
            'LastModified': datetime(2026, 2, 9),
            'ETag': '"abc123"',
            'VersionId': 'v1',
            'StorageClass': 'STANDARD'
        }
        
        metadata = s3_service.get_file_metadata("audio/user/session/file.mp3")
        
        assert metadata['size_bytes'] == 2048
        assert metadata['content_type'] == 'audio/mpeg'
        assert metadata['storage_class'] == 'STANDARD'
    
    def test_list_user_files(self, s3_service, mock_s3_client):
        """Test listing user files."""
        mock_s3_client.list_objects_v2.return_value = {
            'Contents': [
                {'Key': 'audio/user-123/session1/file1.mp3'},
                {'Key': 'audio/user-123/session2/file2.mp3'}
            ]
        }
        
        files = s3_service.list_user_files("user-123")
        
        assert len(files) == 2
        assert 'audio/user-123/session1/file1.mp3' in files


# ============================================================================
# ERROR HANDLING TESTS
# ============================================================================

class TestErrorHandling:
    """Test error handling scenarios."""
    
    def test_no_credentials_error(self):
        """Test initialization without AWS credentials."""
        with patch('api.services.s3_service.boto3.client', side_effect=NoCredentialsError()):
            with pytest.raises(ValueError, match="AWS credentials not configured"):
                S3Service()
    
    def test_client_error_on_upload(self, s3_service, mock_s3_client):
        """Test client error during upload URL generation."""
        mock_s3_client.generate_presigned_post.side_effect = ClientError(
            {'Error': {'Code': 'AccessDenied', 'Message': 'Access Denied'}},
            'GeneratePresignedPost'
        )
        
        with pytest.raises(ValueError, match="Failed to generate upload URL"):
            s3_service.generate_upload_url(
                user_id="user-123",
                filename="audio.mp3",
                content_type="audio/mpeg",
                session_id="session-456"
            )
    
    def test_file_metadata_not_found(self, s3_service, mock_s3_client):
        """Test getting metadata for non-existent file."""
        mock_s3_client.head_object.side_effect = ClientError(
            {'Error': {'Code': '404'}}, 'HeadObject'
        )
        
        with pytest.raises(ValueError, match="Failed to get file metadata"):
            s3_service.get_file_metadata("audio/user/session/missing.mp3")


# ============================================================================
# RUN TESTS
# ============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v"])

"""
S3 Service - Presigned URL Generation for Audio Storage

Part of Track 8 Phase 8.4 - S3 Configuration
Handles presigned URL generation for secure audio uploads/downloads.
"""

import boto3
from botocore.exceptions import ClientError, NoCredentialsError
from datetime import datetime, timedelta
from typing import Optional, Dict
from uuid import uuid4
import logging

from core.config.s3_config import (
    S3_BUCKET_NAME,
    AWS_REGION,
    AWS_ACCESS_KEY_ID,
    AWS_SECRET_ACCESS_KEY,
    PRESIGNED_URL_EXPIRATION,
    MAX_UPLOAD_SIZE_BYTES,
    SERVER_SIDE_ENCRYPTION,
    get_audio_key,
    get_temp_audio_key,
    validate_audio_file,
)

logger = logging.getLogger(__name__)


class S3Service:
    """
    Service for managing S3 audio storage with presigned URLs.
    """
    
    def __init__(self):
        """Initialize S3 client with credentials."""
        try:
            self.s3_client = boto3.client(
                's3',
                region_name=AWS_REGION,
                aws_access_key_id=AWS_ACCESS_KEY_ID,
                aws_secret_access_key=AWS_SECRET_ACCESS_KEY
            )
            self.bucket_name = S3_BUCKET_NAME
        except NoCredentialsError:
            logger.error("AWS credentials not found")
            raise ValueError("AWS credentials not configured")
    
    def generate_upload_url(
        self,
        user_id: str,
        filename: str,
        content_type: str,
        session_id: Optional[str] = None,
        is_temp: bool = False
    ) -> Dict[str, str]:
        """
        Generate presigned URL for file upload.
        
        Args:
            user_id: User UUID
            filename: Original filename
            content_type: MIME type of the file
            session_id: Session UUID (optional, required if not temp)
            is_temp: Whether this is a temporary upload
        
        Returns:
            Dict with url, key, and expiration
        
        Raises:
            ValueError: If file is invalid or parameters missing
        """
        # Validate file
        if not validate_audio_file(filename, content_type):
            raise ValueError(f"Invalid audio file: {filename} ({content_type})")
        
        # Generate S3 key
        if is_temp:
            upload_id = str(uuid4())
            s3_key = get_temp_audio_key(user_id, upload_id, filename)
        else:
            if not session_id:
                raise ValueError("session_id required for permanent uploads")
            s3_key = get_audio_key(user_id, session_id, filename)
        
        # Presigned URL parameters
        params = {
            'Bucket': self.bucket_name,
            'Key': s3_key,
            'ContentType': content_type,
        }
        
        # Add conditions for security
        conditions = [
            {'bucket': self.bucket_name},
            {'key': s3_key},
            {'Content-Type': content_type},
            {'x-amz-server-side-encryption': SERVER_SIDE_ENCRYPTION},
            ['content-length-range', 1, MAX_UPLOAD_SIZE_BYTES],
        ]
        
        try:
            # Generate presigned POST URL (more secure for uploads)
            response = self.s3_client.generate_presigned_post(
                Bucket=self.bucket_name,
                Key=s3_key,
                Fields={
                    'Content-Type': content_type,
                    'x-amz-server-side-encryption': SERVER_SIDE_ENCRYPTION,
                },
                Conditions=conditions,
                ExpiresIn=int(PRESIGNED_URL_EXPIRATION['upload'].total_seconds())
            )
            
            return {
                'url': response['url'],
                'fields': response['fields'],
                'key': s3_key,
                'expires_in': int(PRESIGNED_URL_EXPIRATION['upload'].total_seconds()),
                'max_size_bytes': MAX_UPLOAD_SIZE_BYTES,
            }
        
        except ClientError as e:
            logger.error(f"Error generating upload URL: {str(e)}")
            raise ValueError(f"Failed to generate upload URL: {str(e)}")
    
    def generate_download_url(
        self,
        s3_key: str,
        filename: Optional[str] = None
    ) -> Dict[str, str]:
        """
        Generate presigned URL for file download.
        
        Args:
            s3_key: S3 object key
            filename: Custom filename for download (optional)
        
        Returns:
            Dict with url, key, and expiration
        
        Raises:
            ValueError: If key is invalid
        """
        if not s3_key:
            raise ValueError("s3_key is required")
        
        # Parameters for presigned URL
        params = {
            'Bucket': self.bucket_name,
            'Key': s3_key,
        }
        
        # Add content-disposition for custom filename
        if filename:
            params['ResponseContentDisposition'] = f'attachment; filename="{filename}"'
        
        try:
            # Generate presigned GET URL
            url = self.s3_client.generate_presigned_url(
                'get_object',
                Params=params,
                ExpiresIn=int(PRESIGNED_URL_EXPIRATION['download'].total_seconds())
            )
            
            return {
                'url': url,
                'key': s3_key,
                'expires_in': int(PRESIGNED_URL_EXPIRATION['download'].total_seconds()),
            }
        
        except ClientError as e:
            logger.error(f"Error generating download URL: {str(e)}")
            raise ValueError(f"Failed to generate download URL: {str(e)}")
    
    def check_file_exists(self, s3_key: str) -> bool:
        """
        Check if file exists in S3.
        
        Args:
            s3_key: S3 object key
        
        Returns:
            True if file exists, False otherwise
        """
        try:
            self.s3_client.head_object(Bucket=self.bucket_name, Key=s3_key)
            return True
        except ClientError as e:
            if e.response['Error']['Code'] == '404':
                return False
            logger.error(f"Error checking file existence: {str(e)}")
            raise
    
    def delete_file(self, s3_key: str) -> bool:
        """
        Delete file from S3.
        
        Args:
            s3_key: S3 object key
        
        Returns:
            True if deleted successfully
        """
        try:
            self.s3_client.delete_object(Bucket=self.bucket_name, Key=s3_key)
            logger.info(f"Deleted S3 object: {s3_key}")
            return True
        except ClientError as e:
            logger.error(f"Error deleting file: {str(e)}")
            raise ValueError(f"Failed to delete file: {str(e)}")
    
    def copy_file(self, source_key: str, dest_key: str) -> bool:
        """
        Copy file within S3 bucket (e.g., temp → permanent).
        
        Args:
            source_key: Source S3 key
            dest_key: Destination S3 key
        
        Returns:
            True if copied successfully
        """
        try:
            copy_source = {'Bucket': self.bucket_name, 'Key': source_key}
            self.s3_client.copy_object(
                CopySource=copy_source,
                Bucket=self.bucket_name,
                Key=dest_key,
                ServerSideEncryption=SERVER_SIDE_ENCRYPTION
            )
            logger.info(f"Copied S3 object: {source_key} → {dest_key}")
            return True
        except ClientError as e:
            logger.error(f"Error copying file: {str(e)}")
            raise ValueError(f"Failed to copy file: {str(e)}")
    
    def get_file_metadata(self, s3_key: str) -> Dict[str, any]:
        """
        Get file metadata from S3.
        
        Args:
            s3_key: S3 object key
        
        Returns:
            Dict with size, content_type, last_modified, etc.
        """
        try:
            response = self.s3_client.head_object(Bucket=self.bucket_name, Key=s3_key)
            
            return {
                'size_bytes': response['ContentLength'],
                'content_type': response.get('ContentType'),
                'last_modified': response['LastModified'],
                'etag': response['ETag'].strip('"'),
                'version_id': response.get('VersionId'),
                'storage_class': response.get('StorageClass', 'STANDARD'),
            }
        except ClientError as e:
            logger.error(f"Error getting file metadata: {str(e)}")
            raise ValueError(f"Failed to get file metadata: {str(e)}")
    
    def download_file_bytes(self, s3_key: str) -> bytes:
        """
        Download file content from S3 as bytes.

        Args:
            s3_key: S3 object key

        Returns:
            File content as bytes

        Raises:
            ValueError: If download fails or file not found
        """
        try:
            response = self.s3_client.get_object(
                Bucket=self.bucket_name,
                Key=s3_key,
            )
            return response['Body'].read()
        except ClientError as e:
            error_code = e.response['Error']['Code']
            if error_code == 'NoSuchKey':
                raise ValueError(f"File not found in S3: {s3_key}")
            logger.error(f"Error downloading file from S3: {str(e)}")
            raise ValueError(f"Failed to download file: {str(e)}")

    def list_user_files(self, user_id: str, prefix: str = "audio/") -> list:
        """
        List all files for a user.
        
        Args:
            user_id: User UUID
            prefix: S3 prefix (default: "audio/")
        
        Returns:
            List of file keys
        """
        try:
            prefix_path = f"{prefix}{user_id}/"
            response = self.s3_client.list_objects_v2(
                Bucket=self.bucket_name,
                Prefix=prefix_path
            )
            
            if 'Contents' not in response:
                return []
            
            return [obj['Key'] for obj in response['Contents']]
        
        except ClientError as e:
            logger.error(f"Error listing user files: {str(e)}")
            raise ValueError(f"Failed to list user files: {str(e)}")


# ============================================================================
# DEPENDENCY INJECTION
# ============================================================================

def get_s3_service() -> S3Service:
    """
    Dependency injection for S3Service.
    
    Returns:
        Initialized S3Service instance
    """
    return S3Service()

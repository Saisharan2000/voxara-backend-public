"""
S3 API Router - Presigned URL Endpoints

Part of Track 8 Phase 8.4 - S3 Configuration
Provides endpoints for generating presigned URLs for audio upload/download.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from typing import Optional, Dict
from uuid import UUID

from api.services.s3_service import S3Service, get_s3_service
from api.dependencies import get_current_user_id

router = APIRouter(prefix="/s3", tags=["S3"])


# ============================================================================
# PYDANTIC SCHEMAS
# ============================================================================

class GenerateUploadURLRequest(BaseModel):
    """Request schema for generating upload presigned URL."""
    filename: str = Field(..., description="Original filename")
    content_type: str = Field(..., description="MIME type (e.g., audio/mpeg)")
    session_id: Optional[str] = Field(None, description="Session UUID (required for permanent uploads)")
    is_temp: bool = Field(False, description="Whether this is a temporary upload")


class PresignedUploadURLResponse(BaseModel):
    """Response schema for upload presigned URL."""
    url: str = Field(..., description="Presigned POST URL")
    fields: Dict[str, str] = Field(..., description="Form fields for POST request")
    key: str = Field(..., description="S3 object key")
    expires_in: int = Field(..., description="Expiration time in seconds")
    max_size_bytes: int = Field(..., description="Maximum file size in bytes")


class GenerateDownloadURLRequest(BaseModel):
    """Request schema for generating download presigned URL."""
    s3_key: str = Field(..., description="S3 object key")
    filename: Optional[str] = Field(None, description="Custom download filename")


class PresignedDownloadURLResponse(BaseModel):
    """Response schema for download presigned URL."""
    url: str = Field(..., description="Presigned GET URL")
    key: str = Field(..., description="S3 object key")
    expires_in: int = Field(..., description="Expiration time in seconds")


class FileMetadataResponse(BaseModel):
    """Response schema for file metadata."""
    key: str
    size_bytes: int
    content_type: str
    last_modified: str
    etag: str
    version_id: Optional[str]
    storage_class: str


class FileExistsResponse(BaseModel):
    """Response schema for file existence check."""
    exists: bool
    key: str


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

# ============================================================================
# ENDPOINTS
# ============================================================================

@router.post("/upload-url", response_model=PresignedUploadURLResponse)
def generate_upload_url(
    request: GenerateUploadURLRequest,
    user_id: UUID = Depends(get_current_user_id),
    s3_service: S3Service = Depends(get_s3_service)
):
    """
    Generate presigned URL for uploading audio file to S3.
    
    **Usage:**
    1. Request presigned URL from this endpoint
    2. Use the returned URL and fields to POST file directly to S3
    3. S3 handles the upload securely
    
    **Example:**
    ```python
    # 1. Get presigned URL
    response = requests.post("/s3/upload-url", json={
        "filename": "audio.mp3",
        "content_type": "audio/mpeg",
        "session_id": "abc-123",
        "is_temp": False
    })
    
    # 2. Upload file to S3
    files = {'file': open('audio.mp3', 'rb')}
    requests.post(response['url'], data=response['fields'], files=files)
    ```
    """
    try:
        result = s3_service.generate_upload_url(
            user_id=user_id,
            filename=request.filename,
            content_type=request.content_type,
            session_id=request.session_id,
            is_temp=request.is_temp
        )
        
        return PresignedUploadURLResponse(**result)
    
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate upload URL: {str(e)}"
        )


@router.post("/download-url", response_model=PresignedDownloadURLResponse)
def generate_download_url(
    request: GenerateDownloadURLRequest,
    user_id: UUID = Depends(get_current_user_id),
    s3_service: S3Service = Depends(get_s3_service)
):
    """
    Generate presigned URL for downloading audio file from S3.
    
    **Security:**
    - URL expires after 15 minutes
    - User must own the file (validated via s3_key path)
    
    **Usage:**
    ```python
    response = requests.post("/s3/download-url", json={
        "s3_key": "audio/user-id/session-id/audio.mp3",
        "filename": "my-recording.mp3"  # Optional custom name
    })
    
    download_url = response['url']
    # Use this URL to download the file
    ```
    """
    try:
        # Validate user owns this file (s3_key should start with audio/{user_id}/)
        if not request.s3_key.startswith(f"audio/{user_id}/"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: You don't own this file"
            )
        
        # Check file exists
        if not s3_service.check_file_exists(request.s3_key):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"File not found: {request.s3_key}"
            )
        
        result = s3_service.generate_download_url(
            s3_key=request.s3_key,
            filename=request.filename
        )
        
        return PresignedDownloadURLResponse(**result)
    
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate download URL: {str(e)}"
        )


@router.get("/file-exists/{s3_key:path}", response_model=FileExistsResponse)
def check_file_exists(
    s3_key: str,
    user_id: UUID = Depends(get_current_user_id),
    s3_service: S3Service = Depends(get_s3_service)
):
    """
    Check if a file exists in S3.
    
    **Path Parameter:**
    - s3_key: Full S3 object key (path-encoded)
    """
    try:
        # Validate user owns this file
        if not s3_key.startswith(f"audio/{user_id}/"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: You don't own this file"
            )
        
        exists = s3_service.check_file_exists(s3_key)
        
        return FileExistsResponse(exists=exists, key=s3_key)
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to check file existence: {str(e)}"
        )


@router.get("/file-metadata/{s3_key:path}", response_model=FileMetadataResponse)
def get_file_metadata(
    s3_key: str,
    user_id: UUID = Depends(get_current_user_id),
    s3_service: S3Service = Depends(get_s3_service)
):
    """
    Get metadata for a file in S3.
    
    Returns size, content type, last modified, storage class, etc.
    """
    try:
        # Validate user owns this file
        if not s3_key.startswith(f"audio/{user_id}/"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: You don't own this file"
            )
        
        metadata = s3_service.get_file_metadata(s3_key)
        metadata['key'] = s3_key
        metadata['last_modified'] = metadata['last_modified'].isoformat()
        
        return FileMetadataResponse(**metadata)
    
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get file metadata: {str(e)}"
        )


@router.delete("/file/{s3_key:path}")
def delete_file(
    s3_key: str,
    user_id: UUID = Depends(get_current_user_id),
    s3_service: S3Service = Depends(get_s3_service)
):
    """
    Delete a file from S3.
    
    **Warning:** This is a permanent deletion (though versions may be retained).
    """
    try:
        # Validate user owns this file
        if not s3_key.startswith(f"audio/{user_id}/"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: You don't own this file"
            )
        
        # Check file exists
        if not s3_service.check_file_exists(s3_key):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"File not found: {s3_key}"
            )
        
        s3_service.delete_file(s3_key)
        
        return {
            "success": True,
            "message": f"File deleted: {s3_key}"
        }
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete file: {str(e)}"
        )

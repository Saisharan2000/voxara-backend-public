"""
S3 Configuration for Audio Storage

Part of Track 8 Phase 8.4 - S3 Configuration
Manages audio file storage with versioning, lifecycle policies, and presigned URLs.
"""

import os
from datetime import timedelta

# ============================================================================
# AWS S3 CONFIGURATION
# ============================================================================

# S3 Bucket Configuration
S3_BUCKET_NAME = os.getenv("S3_BUCKET_NAME", "voice-notes-ai-audio-prod")
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")

# AWS Credentials (use IAM role in production)
AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY")

# ============================================================================
# LIFECYCLE POLICIES
# ============================================================================

# Lifecycle policy configuration
LIFECYCLE_POLICIES = {
    "transition_to_glacier_days": 90,  # Move to Glacier after 90 days
    "delete_after_days": 365,          # Delete after 1 year
}

# Archive storage class
GLACIER_STORAGE_CLASS = "GLACIER"

# ============================================================================
# PRESIGNED URL CONFIGURATION
# ============================================================================

# Presigned URL expiration times
PRESIGNED_URL_EXPIRATION = {
    "upload": timedelta(hours=1),      # 1 hour to upload
    "download": timedelta(minutes=15), # 15 minutes to download
}

# Maximum file size for uploads (100 MB)
MAX_UPLOAD_SIZE_BYTES = 100 * 1024 * 1024

# Allowed audio file types
ALLOWED_AUDIO_EXTENSIONS = [
    ".mp3",
    ".wav",
    ".m4a",
    ".webm",
    ".ogg",
    ".flac",
]

ALLOWED_AUDIO_MIME_TYPES = [
    "audio/mpeg",
    "audio/wav",
    "audio/x-wav",
    "audio/mp4",
    "audio/x-m4a",
    "audio/webm",
    "audio/ogg",
    "audio/flac",
]

# ============================================================================
# CORS CONFIGURATION
# ============================================================================

# CORS configuration for presigned URLs
CORS_CONFIGURATION = {
    "CORSRules": [
        {
            "AllowedOrigins": [
                "http://localhost:3000",  # Local development
                "https://voice-notes-ai.com",  # Production
                "https://*.voice-notes-ai.com",  # Subdomains
            ],
            "AllowedMethods": ["GET", "PUT", "POST", "DELETE"],
            "AllowedHeaders": ["*"],
            "ExposeHeaders": ["ETag", "x-amz-request-id"],
            "MaxAgeSeconds": 3600,
        }
    ]
}

# ============================================================================
# VERSIONING CONFIGURATION
# ============================================================================

# Enable S3 versioning for data protection
VERSIONING_ENABLED = True

# ============================================================================
# ENCRYPTION CONFIGURATION
# ============================================================================

# Server-side encryption (AES-256)
SERVER_SIDE_ENCRYPTION = "AES256"

# ============================================================================
# S3 KEY STRUCTURE
# ============================================================================

def get_audio_key(user_id: str, session_id: str, filename: str) -> str:
    """
    Generate S3 key for audio file.
    
    Structure: audio/{user_id}/{session_id}/{filename}
    
    Args:
        user_id: User UUID
        session_id: Session UUID
        filename: Original filename
    
    Returns:
        S3 key path
    """
    return f"audio/{user_id}/{session_id}/{filename}"


def get_temp_audio_key(user_id: str, upload_id: str, filename: str) -> str:
    """
    Generate S3 key for temporary upload.
    
    Structure: temp/{user_id}/{upload_id}/{filename}
    
    Args:
        user_id: User UUID
        upload_id: Unique upload identifier
        filename: Original filename
    
    Returns:
        S3 key path
    """
    return f"temp/{user_id}/{upload_id}/{filename}"


def validate_audio_file(filename: str, content_type: str = None) -> bool:
    """
    Validate audio file extension and content type.
    
    Args:
        filename: File name to validate
        content_type: MIME type (optional)
    
    Returns:
        True if valid, False otherwise
    """
    # Check extension
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        return False
    
    # Check content type if provided
    if content_type and content_type not in ALLOWED_AUDIO_MIME_TYPES:
        return False
    
    return True


# ============================================================================
# BUCKET POLICY (for reference - apply via AWS Console/Terraform)
# ============================================================================

BUCKET_POLICY_TEMPLATE = """
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "AllowPresignedURLAccess",
      "Effect": "Allow",
      "Principal": "*",
      "Action": [
        "s3:GetObject",
        "s3:PutObject"
      ],
      "Resource": "arn:aws:s3:::{bucket_name}/*",
      "Condition": {
        "StringLike": {
          "aws:Referer": [
            "https://voice-notes-ai.com/*",
            "http://localhost:3000/*"
          ]
        }
      }
    }
  ]
}
"""

# ============================================================================
# LIFECYCLE POLICY — applied to voice-notes-ai-audio-prod (us-east-1)
# Last applied: 2026-05-02 (Stage 6: tightened temp/ from 7d to 1d)
# ============================================================================

LIFECYCLE_POLICY = """
{
  "Rules": [
    {
      "ID": "audio-lifecycle",
      "Filter": { "Prefix": "audio/" },
      "Status": "Enabled",
      "Transitions": [
        { "Days": 90, "StorageClass": "GLACIER" }
      ],
      "Expiration": { "Days": 365 },
      "NoncurrentVersionExpiration": { "NoncurrentDays": 30 },
      "AbortIncompleteMultipartUpload": { "DaysAfterInitiation": 7 }
    },
    {
      "ID": "cleanup-temp-uploads",
      "Filter": { "Prefix": "temp/" },
      "Status": "Enabled",
      "Expiration": { "Days": 1 },
      "AbortIncompleteMultipartUpload": { "DaysAfterInitiation": 7 }
    }
  ]
}
"""

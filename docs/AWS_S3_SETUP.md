# AWS S3 Configuration Guide

**Track 8 Phase 8.4 - S3 Audio Storage Setup**

This guide documents the AWS S3 bucket configuration for voice-notes-ai audio storage.

---

## Table of Contents

1. [Overview](#overview)
2. [Bucket Configuration](#bucket-configuration)
3. [IAM Credentials](#iam-credentials)
4. [Environment Variables](#environment-variables)
5. [Verification](#verification)
6. [Troubleshooting](#troubleshooting)

---

## Overview

**Purpose:** Store user audio recordings with presigned URLs for secure upload/download.

**Architecture:**
- **Presigned Upload URLs:** Frontend uploads directly to S3 (1-hour expiration)
- **Presigned Download URLs:** Frontend downloads directly from S3 (15-minute expiration)
- **Lifecycle Management:** Auto-archive to Glacier after 90 days, delete after 365 days
- **Security:** Server-side encryption (AES256), versioning, CORS restrictions

**Bucket Details:**
- **Name:** `voice-notes-ai-audio-prod`
- **Region:** `us-east-1`
- **Estimated Cost:** ~$0.023/GB/month (Standard), ~$0.004/GB/month (Glacier)

---

## Bucket Configuration

### Step 1: Create S3 Bucket

1. Navigate to [AWS S3 Console](https://s3.console.aws.amazon.com/s3/home)
2. Click **"Create bucket"**
3. Configure:
   - **Bucket name:** `voice-notes-ai-audio-prod`
   - **AWS Region:** `US East (N. Virginia) us-east-1`
   - **Object Ownership:** ACLs disabled (recommended)
   - **Block Public Access:** Keep all 4 settings **ENABLED** (presigned URLs work with private buckets)
   - **Bucket Versioning:** **ENABLE** (for data protection)
   - **Default encryption:** Server-side encryption with Amazon S3-managed keys (SSE-S3)
4. Click **"Create bucket"**

---

### Step 2: Configure CORS

CORS allows frontend (localhost + production) to upload/download files.

1. Go to bucket → **Permissions** tab → **CORS** section
2. Click **"Edit"**
3. Paste the following JSON:

```json
[
  {
    "AllowedHeaders": [
      "*"
    ],
    "AllowedMethods": [
      "GET",
      "PUT",
      "POST",
      "DELETE"
    ],
    "AllowedOrigins": [
      "http://localhost:3000",
      "http://localhost:5173",
      "https://voice-notes-ai.com",
      "https://www.voice-notes-ai.com"
    ],
    "ExposeHeaders": [
      "ETag",
      "x-amz-server-side-encryption",
      "x-amz-request-id",
      "x-amz-id-2"
    ],
    "MaxAgeSeconds": 3600
  }
]
```

4. Click **"Save changes"**

**Note:** Add additional frontend domains as needed (e.g., staging environments).

---

### Step 3: Configure Lifecycle Policies

Automatic archival to Glacier (90d) and deletion (365d) to reduce storage costs.

1. Go to bucket → **Management** tab → **Lifecycle rules**
2. Click **"Create lifecycle rule"**

#### Rule 1: Archive to Glacier

- **Rule name:** `archive-to-glacier`
- **Rule scope:** Apply to all objects in the bucket
- **Lifecycle rule actions:**
  - ✅ **Transition current versions of objects between storage classes**
  - Days after object creation: `90`
  - Storage class: `Glacier Flexible Retrieval`
- Click **"Create rule"**

#### Rule 2: Delete Old Files

- **Rule name:** `delete-old-files`
- **Rule scope:** Apply to all objects in the bucket
- **Lifecycle rule actions:**
  - ✅ **Permanently delete current versions of objects**
  - Days after object creation: `365`
- Click **"Create rule"**

#### Rule 3: Cleanup Temporary Uploads

- **Rule name:** `cleanup-temp-uploads`
- **Rule scope:** 
  - ✅ **Limit the scope of this rule using one or more filters**
  - Prefix: `temp/`
- **Lifecycle rule actions:**
  - ✅ **Permanently delete current versions of objects**
  - Days after object creation: `7`
- Click **"Create rule"**

---

### Step 4: Configure Bucket Policy (Optional)

Bucket policy is **NOT required** for presigned URLs to work. However, you can add one for additional security.

**Recommended Policy:** Allow presigned URL access only (deny direct access).

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "AllowPresignedURLAccess",
      "Effect": "Deny",
      "Principal": "*",
      "Action": "s3:*",
      "Resource": [
        "arn:aws:s3:::voice-notes-ai-audio-prod",
        "arn:aws:s3:::voice-notes-ai-audio-prod/*"
      ],
      "Condition": {
        "StringNotLike": {
          "aws:UserAgent": "*"
        }
      }
    }
  ]
}
```

**Note:** Test presigned URLs work before applying restrictive policies.

---

## IAM Credentials

### Step 1: Create IAM User

1. Navigate to [IAM Console](https://console.aws.amazon.com/iam/)
2. Click **"Users"** → **"Add users"**
3. **User name:** `voice-notes-ai-s3-backend`
4. **Select AWS credential type:** Access key - Programmatic access
5. Click **"Next: Permissions"**

---

### Step 2: Attach IAM Policy

Create a policy with minimal permissions (least privilege principle).

1. Click **"Attach existing policies directly"** → **"Create policy"**
2. Switch to **JSON** tab
3. Paste the following:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ListBucket",
      "Effect": "Allow",
      "Action": "s3:ListBucket",
      "Resource": "arn:aws:s3:::voice-notes-ai-audio-prod"
    },
    {
      "Sid": "ObjectAccess",
      "Effect": "Allow",
      "Action": [
        "s3:GetObject",
        "s3:PutObject",
        "s3:DeleteObject"
      ],
      "Resource": "arn:aws:s3:::voice-notes-ai-audio-prod/*"
    },
    {
      "Sid": "GeneratePresignedURLs",
      "Effect": "Allow",
      "Action": [
        "s3:GetObject",
        "s3:PutObject"
      ],
      "Resource": "arn:aws:s3:::voice-notes-ai-audio-prod/*"
    }
  ]
}
```

4. Click **"Review policy"**
5. **Name:** `VoiceNotesAI-S3-Access`
6. Click **"Create policy"**
7. Go back to the user creation flow, refresh policies, and attach `VoiceNotesAI-S3-Access`

---

### Step 3: Save Access Keys

1. Complete user creation
2. **IMPORTANT:** Copy the **Access Key ID** and **Secret Access Key**
3. Store them securely (you won't be able to view the secret key again)

**Example:**
```
Access Key ID: AKIAIOSFODNN7EXAMPLE
Secret Access Key: wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY
```

---

## Environment Variables

### Step 1: Update `.env` File

Add the following to `backend_v2/.env`:

```bash
# AWS S3 Configuration (Track 8 Phase 8.4)
AWS_ACCESS_KEY_ID=your-access-key-id-here
AWS_SECRET_ACCESS_KEY=your-secret-access-key-here
S3_BUCKET_NAME=voice-notes-ai-audio-prod
AWS_REGION=us-east-1
```

**Replace:** `your-access-key-id-here` and `your-secret-access-key-here` with actual credentials.

---

### Step 2: Update `.env.example`

Add the same variables (without real values) to `backend_v2/.env.example`:

```bash
# AWS S3 Configuration (Track 8 Phase 8.4)
AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE
AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY
S3_BUCKET_NAME=voice-notes-ai-audio-prod
AWS_REGION=us-east-1
```

---

### Step 3: Install Dependencies

```powershell
cd backend_v2
.\venv\Scripts\Activate.ps1   # Activate virtual environment
pip install boto3 python-dotenv
```

---

## Verification

### Step 1: Test AWS Credentials

Run this Python snippet to verify credentials:

```python
import boto3
from botocore.exceptions import NoCredentialsError

try:
    s3 = boto3.client('s3', region_name='us-east-1')
    response = s3.list_buckets()
    print("✅ AWS credentials valid!")
    print(f"Found {len(response['Buckets'])} buckets")
except NoCredentialsError:
    print("❌ No AWS credentials found")
except Exception as e:
    print(f"❌ Error: {e}")
```

---

### Step 2: Test Presigned URL Generation

```python
from api.services.s3_service import get_s3_service

s3_service = get_s3_service()

# Generate upload URL
result = s3_service.generate_upload_url(
    user_id="test-user",
    filename="test.mp3",
    content_type="audio/mpeg",
    session_id="test-session"
)

print("✅ Upload URL generated successfully!")
print(f"URL: {result['url'][:50]}...")
print(f"Key: {result['key']}")
```

---

### Step 3: Run Integration Tests

```powershell
cd backend_v2
pytest tests/test_s3_integration.py -v
```

**Expected output:** All tests pass (14 tests total).

---

## Troubleshooting

### Issue 1: NoCredentialsError

**Error:** `Unable to locate credentials`

**Solution:**
1. Verify `.env` file has correct `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`
2. Ensure `python-dotenv` is installed: `pip install python-dotenv`
3. Restart FastAPI server to reload environment variables

---

### Issue 2: Access Denied (403)

**Error:** `An error occurred (AccessDenied) when calling the PutObject operation: Access Denied`

**Solution:**
1. Verify IAM policy allows `s3:PutObject` action
2. Check bucket policy doesn't deny access
3. Confirm IAM user has policy attached

---

### Issue 3: CORS Errors in Frontend

**Error:** `Access to fetch at 'https://s3.amazonaws.com/...' from origin 'http://localhost:3000' has been blocked by CORS policy`

**Solution:**
1. Verify CORS configuration in S3 bucket (Step 2 above)
2. Ensure frontend origin is listed in `AllowedOrigins`
3. Clear browser cache and retry

---

### Issue 4: Presigned URL Expired

**Error:** `Request has expired`

**Solution:**
- Upload URLs expire after **1 hour**
- Download URLs expire after **15 minutes**
- Generate a new presigned URL if expired
- Frontend should handle expiration and request new URL

---

### Issue 5: File Too Large

**Error:** `EntityTooLarge: Your proposed upload exceeds the maximum allowed size`

**Solution:**
- Maximum upload size: **100 MB** (configured in `s3_config.py`)
- Increase `MAX_UPLOAD_SIZE_BYTES` if needed (not recommended)
- Implement client-side compression before upload

---

## Next Steps

After completing S3 setup:

1. ✅ Test presigned upload URL in frontend
2. ✅ Test presigned download URL in frontend
3. ✅ Verify lifecycle policies work (wait 90 days or use AWS CLI to simulate)
4. ✅ Monitor S3 costs in AWS Cost Explorer
5. ✅ Implement error handling in frontend for expired URLs
6. ✅ Add CloudWatch alarms for:
   - Bucket size > 100 GB
   - Monthly cost > $50
   - Failed upload/download rate > 5%

---

## References

- [AWS S3 Documentation](https://docs.aws.amazon.com/s3/)
- [Presigned URLs Guide](https://docs.aws.amazon.com/AmazonS3/latest/userguide/PresignedUrlUploadObject.html)
- [boto3 S3 Documentation](https://boto3.amazonaws.com/v1/documentation/api/latest/reference/services/s3.html)
- [S3 Lifecycle Policies](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lifecycle-mgmt.html)
- [S3 CORS Configuration](https://docs.aws.amazon.com/AmazonS3/latest/userguide/cors.html)

---

**Created:** Track 8 Phase 8.4 - S3 Configuration  
**Author:** Dev Agent  
**Last Updated:** 2026-02-09

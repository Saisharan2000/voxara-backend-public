"""
Verify AWS S3 Access and Configuration

Tests:
1. AWS credentials are valid
2. S3 bucket exists
3. Can list bucket contents
4. Can generate presigned URLs
"""

import os
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
import boto3
from botocore.exceptions import NoCredentialsError, ClientError

# Load environment variables
load_dotenv()


def verify_env_variables():
    """Verify required environment variables are set."""
    print("=" * 60)
    print("Step 1: Verifying Environment Variables")
    print("=" * 60)
    
    required_vars = [
        'AWS_ACCESS_KEY_ID',
        'AWS_SECRET_ACCESS_KEY',
        'AWS_REGION',
        'S3_BUCKET_NAME'
    ]
    
    missing = []
    for var in required_vars:
        value = os.getenv(var)
        if not value:
            missing.append(var)
            print(f"❌ {var}: NOT SET")
        else:
            # Mask sensitive values
            if 'SECRET' in var or 'KEY' in var:
                masked = value[:4] + '*' * (len(value) - 8) + value[-4:] if len(value) > 8 else '****'
                print(f"✅ {var}: {masked}")
            else:
                print(f"✅ {var}: {value}")
    
    if missing:
        print(f"\n❌ Missing environment variables: {', '.join(missing)}")
        print("Please add them to backend_v2/.env")
        return False
    
    print("\n✅ All environment variables configured\n")
    return True


def verify_aws_credentials():
    """Verify AWS credentials are valid."""
    print("=" * 60)
    print("Step 2: Verifying AWS Credentials")
    print("=" * 60)
    
    try:
        s3 = boto3.client(
            's3',
            region_name=os.getenv('AWS_REGION'),
            aws_access_key_id=os.getenv('AWS_ACCESS_KEY_ID'),
            aws_secret_access_key=os.getenv('AWS_SECRET_ACCESS_KEY')
        )
        
        print(f"✅ AWS credentials loaded")
        print(f"✅ Region: {os.getenv('AWS_REGION')}")
        print(f"✅ Access Key ID: {os.getenv('AWS_ACCESS_KEY_ID')[:12]}...")
        print("\n⚠️  Note: Skipping ListBuckets check (not required by IAM policy)")
        print("   Testing bucket access in next step instead...\n")
        
        return True, s3
        
    except NoCredentialsError:
        print("❌ No AWS credentials found")
        print("Ensure AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY are in .env")
        return False, None
        
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        return False, None


def verify_bucket_exists(s3_client):
    """Verify the configured S3 bucket exists."""
    print("=" * 60)
    print("Step 3: Verifying S3 Bucket")
    print("=" * 60)
    
    bucket_name = os.getenv('S3_BUCKET_NAME')
    
    try:
        # Check if bucket exists
        s3_client.head_bucket(Bucket=bucket_name)
        print(f"✅ Bucket exists: {bucket_name}")
        
        # Get bucket location
        try:
            location = s3_client.get_bucket_location(Bucket=bucket_name)
            region = location['LocationConstraint'] or 'us-east-1'
            print(f"✅ Bucket region: {region}")
        except:
            print(f"⚠️  Could not determine bucket region (non-critical)")
        
        # Check bucket versioning
        try:
            versioning = s3_client.get_bucket_versioning(Bucket=bucket_name)
            status = versioning.get('Status', 'Disabled')
            print(f"✅ Versioning: {status}")
        except:
            print(f"⚠️  Could not check versioning status (non-critical)")
        
        print()
        return True
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        if error_code == '404':
            print(f"❌ Bucket does not exist: {bucket_name}")
        elif error_code == '403':
            print(f"❌ Access denied to bucket: {bucket_name}")
            print("Check IAM policy permissions")
        else:
            print(f"❌ Error accessing bucket: {e}")
        return False
        
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        return False


def verify_bucket_access(s3_client):
    """Verify we can list bucket contents."""
    print("=" * 60)
    print("Step 4: Verifying Bucket Access Permissions")
    print("=" * 60)
    
    bucket_name = os.getenv('S3_BUCKET_NAME')
    
    try:
        # List objects in bucket
        response = s3_client.list_objects_v2(
            Bucket=bucket_name,
            MaxKeys=10
        )
        
        object_count = response.get('KeyCount', 0)
        print(f"✅ Can list bucket contents")
        print(f"✅ Found {object_count} object(s) in bucket")
        
        if object_count > 0:
            print("\nFirst few objects:")
            for obj in response.get('Contents', [])[:5]:
                size_kb = obj['Size'] / 1024
                print(f"   - {obj['Key']} ({size_kb:.2f} KB)")
        
        print()
        return True
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        if error_code == 'AccessDenied':
            print(f"❌ Access denied: Cannot list bucket contents")
            print("Check IAM policy has 's3:ListBucket' permission")
        else:
            print(f"❌ Error listing bucket: {e}")
        return False
        
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        return False


def verify_presigned_url_generation(s3_client):
    """Verify we can generate presigned URLs."""
    print("=" * 60)
    print("Step 5: Verifying Presigned URL Generation")
    print("=" * 60)
    
    bucket_name = os.getenv('S3_BUCKET_NAME')
    test_key = "audio/test-user/test-session/test-file.mp3"
    
    try:
        # Generate presigned POST URL (for upload)
        post_params = s3_client.generate_presigned_post(
            Bucket=bucket_name,
            Key=test_key,
            Fields={'Content-Type': 'audio/mpeg'},
            Conditions=[
                {'Content-Type': 'audio/mpeg'},
                ['content-length-range', 1, 104857600]  # 100 MB max
            ],
            ExpiresIn=3600
        )
        
        print(f"✅ Can generate presigned POST URLs (upload)")
        print(f"   URL: {post_params['url'][:50]}...")
        print(f"   Key: {test_key}")
        print(f"   Expires in: 3600 seconds (1 hour)")
        
        # Generate presigned GET URL (for download)
        get_url = s3_client.generate_presigned_url(
            'get_object',
            Params={
                'Bucket': bucket_name,
                'Key': test_key
            },
            ExpiresIn=900
        )
        
        print(f"\n✅ Can generate presigned GET URLs (download)")
        print(f"   URL: {get_url[:50]}...")
        print(f"   Expires in: 900 seconds (15 minutes)")
        
        print()
        return True
        
    except ClientError as e:
        print(f"❌ Error generating presigned URLs: {e}")
        return False
        
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        return False


def main():
    """Run all verification steps."""
    print("\n" + "=" * 60)
    print("AWS S3 Configuration Verification (Phase 8.4)")
    print("=" * 60 + "\n")
    
    # Step 1: Check environment variables
    if not verify_env_variables():
        print("\n❌ VERIFICATION FAILED: Environment variables not configured")
        sys.exit(1)
    
    # Step 2: Verify AWS credentials
    creds_valid, s3_client = verify_aws_credentials()
    if not creds_valid:
        print("\n❌ VERIFICATION FAILED: Invalid AWS credentials")
        sys.exit(1)
    
    # Step 3: Verify bucket exists
    if not verify_bucket_exists(s3_client):
        print("\n❌ VERIFICATION FAILED: Bucket does not exist or is inaccessible")
        sys.exit(1)
    
    # Step 4: Verify bucket access
    if not verify_bucket_access(s3_client):
        print("\n❌ VERIFICATION FAILED: Cannot access bucket contents")
        sys.exit(1)
    
    # Step 5: Verify presigned URL generation
    if not verify_presigned_url_generation(s3_client):
        print("\n❌ VERIFICATION FAILED: Cannot generate presigned URLs")
        sys.exit(1)
    
    # All checks passed
    print("=" * 60)
    print("✅ ALL VERIFICATION CHECKS PASSED")
    print("=" * 60)
    print("\nAWS S3 is configured correctly and ready to use!")
    print("\nNext steps:")
    print("1. ✅ S3 configuration complete (Phase 8.4)")
    print("2. ⏭️  Proceed to Phase 8.5 (PITR Documentation)")
    print("3. ✅ Run integration tests: pytest tests/test_s3_integration.py -v")
    print()


if __name__ == "__main__":
    main()

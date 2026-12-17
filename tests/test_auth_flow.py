"""
Test auth flows with Supabase.

This test file demonstrates how to:
1. Sign up a new user
2. Sign in with credentials
3. Verify JWT token
4. Make authenticated API requests

Run with: pytest tests/test_auth_flow.py -v
"""

import os
import pytest
from supabase import create_client, Client


@pytest.fixture
def supabase_client() -> Client:
    """Create Supabase client for testing."""
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_ANON_KEY")  # Use anon key for client-side operations
    
    if not url or not key:
        pytest.skip("SUPABASE_URL and SUPABASE_ANON_KEY must be set")
    
    return create_client(url, key)


def test_signup_flow(supabase_client: Client):
    """Test user signup flow."""
    # Generate unique email for test
    import uuid
    test_email = f"test-{uuid.uuid4()}@example.com"
    test_password = "TestPassword123!@#"
    
    # Sign up
    response = supabase_client.auth.sign_up({
        "email": test_email,
        "password": test_password,
    })
    
    assert response.user is not None
    assert response.user.email == test_email
    assert response.session is not None
    assert response.session.access_token is not None
    
    print(f"\n✅ Signup successful!")
    print(f"   User ID: {response.user.id}")
    print(f"   Email: {response.user.email}")
    print(f"   JWT: {response.session.access_token[:50]}...")


def test_signin_flow(supabase_client: Client):
    """Test user sign-in flow."""
    # First create a test user
    import uuid
    test_email = f"test-{uuid.uuid4()}@example.com"
    test_password = "TestPassword123!@#"
    
    # Sign up
    supabase_client.auth.sign_up({
        "email": test_email,
        "password": test_password,
    })
    
    # Sign out
    supabase_client.auth.sign_out()
    
    # Sign in
    response = supabase_client.auth.sign_in_with_password({
        "email": test_email,
        "password": test_password,
    })
    
    assert response.user is not None
    assert response.session is not None
    assert response.session.access_token is not None
    
    print(f"\n✅ Sign-in successful!")
    print(f"   JWT: {response.session.access_token[:50]}...")


def test_token_verification(supabase_client: Client):
    """Test JWT token verification."""
    # Create and sign in user
    import uuid
    test_email = f"test-{uuid.uuid4()}@example.com"
    test_password = "TestPassword123!@#"
    
    signup_response = supabase_client.auth.sign_up({
        "email": test_email,
        "password": test_password,
    })
    
    token = signup_response.session.access_token
    
    # Verify token
    user = supabase_client.auth.get_user(token)
    
    assert user.user is not None
    assert user.user.id == signup_response.user.id
    assert user.user.email == test_email
    
    print(f"\n✅ Token verification successful!")
    print(f"   User ID: {user.user.id}")


def test_invalid_credentials(supabase_client: Client):
    """Test that invalid credentials are rejected."""
    with pytest.raises(Exception) as exc_info:
        supabase_client.auth.sign_in_with_password({
            "email": "nonexistent@example.com",
            "password": "WrongPassword123!",
        })
    
    print(f"\n✅ Invalid credentials correctly rejected")
    print(f"   Error: {exc_info.value}")


if __name__ == "__main__":
    # Quick manual test
    print("=" * 60)
    print("Testing Supabase Auth Flows")
    print("=" * 60)
    
    # Load environment
    from dotenv import load_dotenv
    load_dotenv()
    
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_ANON_KEY")
    
    if not url or not key:
        print("❌ Please set SUPABASE_URL and SUPABASE_ANON_KEY in .env")
        exit(1)
    
    client = create_client(url, key)
    
    # Run basic test
    import uuid
    email = f"test-{uuid.uuid4()}@example.com"
    password = "Test123!@#"
    
    print(f"\n1. Creating test user: {email}")
    response = client.auth.sign_up({"email": email, "password": password})
    print(f"   ✅ User created: {response.user.id}")
    print(f"   ✅ JWT received: {response.session.access_token[:50]}...")
    
    print(f"\n2. Verifying JWT")
    user = client.auth.get_user(response.session.access_token)
    print(f"   ✅ Token verified for: {user.user.email}")
    
    print(f"\n3. Signing out")
    client.auth.sign_out()
    print(f"   ✅ Signed out")
    
    print(f"\n4. Signing in")
    signin = client.auth.sign_in_with_password({"email": email, "password": password})
    print(f"   ✅ Signed in: {signin.user.email}")
    
    print("\n" + "=" * 60)
    print("All tests passed! ✅")
    print("=" * 60)

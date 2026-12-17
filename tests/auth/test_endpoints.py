"""
Tests for auth API endpoints.

Tests Section 3.2 (Request Context) and Section 7 (Feature Gating).
"""

import pytest
from fastapi.testclient import TestClient
from fastapi import FastAPI
from auth.endpoints import router
from auth.middleware import get_current_user, get_user_profile
from auth.models import AuthUser, UserProfile
from datetime import datetime


# Create test app
app = FastAPI()
app.include_router(router)


def get_test_client():
    """Get a fresh test client. Does NOT reset dependency overrides."""
    return TestClient(app)


class TestAuthEndpoints:
    """Test authentication endpoints (Section 3)."""
    
    def test_signup_success(self, mocker):
        """Test successful user signup."""
        from auth.operations import SignupResult
        from auth.models import AuthUser, UserProfile
        from datetime import datetime
        
        # Mock signup operation
        mock_result = SignupResult(
            user=AuthUser(
                user_id="test-user-id",
                email="test@example.com",
                email_confirmed_at=None,
                created_at=datetime.now(),
            ),
            profile=UserProfile(
                user_id="test-user-id",
                plan_type="free",
                transcription_credits=100,
                created_at=datetime.now(),
            ),
            session_token="mock-jwt-token",
        )
        
        mocker.patch("auth.endpoints.signup", return_value=mock_result)
        
        client = get_test_client()
        response = client.post(
            "/api/auth/signup",
            json={"email": "test@example.com", "password": "password123"},
        )
        
        assert response.status_code == 201
        data = response.json()
        assert data["user_id"] == "test-user-id"
        assert data["email"] == "test@example.com"
        assert data["access_token"] == "mock-jwt-token"
    
    def test_login_success(self, mocker):
        """Test successful user login."""
        from auth.operations import LoginResult
        from auth.models import AuthUser
        from datetime import datetime
        
        mock_result = LoginResult(
            user=AuthUser(
                user_id="test-user-id",
                email="test@example.com",
                email_confirmed_at=datetime.now(),
                created_at=datetime.now(),
            ),
            session_token="mock-jwt-token",
        )
        
        mocker.patch("auth.endpoints.login", return_value=mock_result)
        
        client = get_test_client()
        response = client.post(
            "/api/auth/login",
            json={"email": "test@example.com", "password": "password123"},
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["user_id"] == "test-user-id"
        assert data["access_token"] == "mock-jwt-token"
    
    def test_login_invalid_credentials(self, mocker):
        """Test login with invalid credentials."""
        mocker.patch("auth.endpoints.login", side_effect=Exception("Invalid"))
        
        client = get_test_client()
        response = client.post(
            "/api/auth/login",
            json={"email": "wrong@example.com", "password": "wrong"},
        )
        
        assert response.status_code == 401
    
    def test_get_profile_requires_auth(self):
        """Test that /profile endpoint requires authentication."""
        client = get_test_client()
        response = client.get("/api/auth/profile")
        assert response.status_code == 401
    
    def test_get_profile_success(self, mocker):
        """Test successful profile fetch (Section 2.1)."""
        mock_user = AuthUser(
            user_id="test-user-id",
            email="test@example.com",
            email_confirmed_at=datetime.now(),
            created_at=datetime.now(),
        )
        
        mock_profile = UserProfile(
            user_id="test-user-id",
            plan_type="free",
            transcription_credits=100,
            created_at=datetime.now(),
        )
        
        # Override FastAPI dependencies BEFORE creating client
        app.dependency_overrides[get_current_user] = lambda: mock_user
        app.dependency_overrides[get_user_profile] = lambda: mock_profile
        
        try:
            client = get_test_client()
            response = client.get(
                "/api/auth/profile",
                headers={"Authorization": "Bearer mock-token"},
            )
            
            assert response.status_code == 200
            data = response.json()
            assert data["user_id"] == "test-user-id"
            assert data["plan_type"] == "free"
            assert data["transcription_credits"] == 100
            assert data["has_credits"] is True
            assert data["is_premium"] is False
        finally:
            app.dependency_overrides = {}  # Clean up


class TestCreditEndpoints:
    """Test credit accounting endpoints (Section 8)."""
    
    def test_get_credits_requires_auth(self):
        """Test that /credits endpoint requires authentication.
        
        Note: FastAPI returns 422 when a required dependency (get_user_profile) 
        cannot be resolved, which happens when authentication fails.
        """
        client = get_test_client()
        response = client.get("/api/auth/credits")
        # FastAPI returns 422 for unresolvable dependencies
        assert response.status_code in (401, 422)
    
    def test_get_credits_success(self, mocker):
        """Test successful credit balance query."""
        mock_profile = UserProfile(
            user_id="test-user-id",
            plan_type="free",
            transcription_credits=50,
            created_at=datetime.now(),
        )
        
        # Override FastAPI dependency BEFORE creating client
        app.dependency_overrides[get_user_profile] = lambda: mock_profile
        
        try:
            client = get_test_client()
            response = client.get(
                "/api/auth/credits",
                headers={"Authorization": "Bearer mock-token"},
            )
            
            assert response.status_code == 200
            data = response.json()
            assert data["transcription_credits"] == 50
            assert data["has_credits"] is True
        finally:
            app.dependency_overrides = {}  # Clean up
    
    def test_deduct_credits_success(self, mocker):
        """Test successful credit deduction (Section 8)."""
        mock_user = AuthUser(
            user_id="test-user-id",
            email="test@example.com",
            email_confirmed_at=datetime.now(),
            created_at=datetime.now(),
        )
        
        mock_profile = UserProfile(
            user_id="test-user-id",
            plan_type="free",
            transcription_credits=100,
            created_at=datetime.now(),
        )
        
        # Override FastAPI dependencies BEFORE creating client
        app.dependency_overrides[get_current_user] = lambda: mock_user
        app.dependency_overrides[get_user_profile] = lambda: mock_profile
        
        # Mock the deduct_credits operation
        mocker.patch("auth.endpoints.deduct_credits", return_value=99)
        
        try:
            client = get_test_client()
            response = client.post(
                "/api/auth/credits/deduct",
                json={"amount": 1},
                headers={"Authorization": "Bearer mock-token"},
            )
            
            if response.status_code != 200:
                print(f"Status: {response.status_code}")
                print(f"Response: {response.json()}")
            
            assert response.status_code == 200
            data = response.json()
            assert data["credits_remaining"] == 99
            assert data["amount_deducted"] == 1
        finally:
            app.dependency_overrides = {}  # Clean up
    
    def test_deduct_credits_insufficient_balance(self, mocker):
        """Test credit deduction with insufficient balance (Section 7.2)."""
        mock_user = AuthUser(
            user_id="test-user-id",
            email="test@example.com",
            email_confirmed_at=datetime.now(),
            created_at=datetime.now(),
        )
        
        mock_profile = UserProfile(
            user_id="test-user-id",
            plan_type="free",
            transcription_credits=5,
            created_at=datetime.now(),
        )
        
        # Override FastAPI dependencies BEFORE creating client
        app.dependency_overrides[get_current_user] = lambda: mock_user
        app.dependency_overrides[get_user_profile] = lambda: mock_profile
        
        # Mock deduct_credits to raise ValueError for insufficient credits
        mocker.patch(
            "auth.endpoints.deduct_credits",
            side_effect=ValueError("Insufficient credits: balance=5, required=10")
        )
        
        try:
            client = get_test_client()
            response = client.post(
                "/api/auth/credits/deduct",
                json={"amount": 10},
                headers={"Authorization": "Bearer mock-token"},
            )
            
            assert response.status_code == 402  # Payment required
            assert "Insufficient credits" in response.json()["detail"]
        finally:
            app.dependency_overrides = {}  # Clean up

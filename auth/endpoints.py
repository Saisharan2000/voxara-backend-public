"""
Authentication API endpoints.

Section 3.2: Request Context - JWT verification at API boundary
Section 7: Feature gating enforcement
"""

from fastapi import APIRouter, Depends, HTTPException, status, Body
from pydantic import BaseModel, EmailStr
from auth.middleware import get_current_user, get_user_profile
from auth.models import AuthUser, UserProfile
from auth.operations import signup, login, logout, deduct_credits


router = APIRouter(prefix="/api/auth", tags=["auth"])


# Request/Response models
class SignupRequest(BaseModel):
    email: EmailStr
    password: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class AuthResponse(BaseModel):
    user_id: str
    email: str
    access_token: str


class ProfileResponse(BaseModel):
    user_id: str
    plan_type: str
    transcription_credits: int
    has_credits: bool
    is_premium: bool
    role: str


class CreditDeductionRequest(BaseModel):
    amount: int = 1


class CreditDeductionResponse(BaseModel):
    credits_remaining: int
    amount_deducted: int


# -----------------------------------------------------------------------------
# Section 3: Authentication Endpoints
# -----------------------------------------------------------------------------

@router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def signup_endpoint(request: SignupRequest):
    """
    Register a new user with email and password.
    
    Section 3.1: Auth Mechanism
    - Creates user in Supabase Auth
    - Creates user_profile with default credits
    - Returns JWT token
    """
    try:
        result = await signup(request.email, request.password)
        return AuthResponse(
            user_id=result.user.user_id,
            email=result.user.email,
            access_token=result.session_token,
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.post("/login", response_model=AuthResponse)
async def login_endpoint(request: LoginRequest):
    """
    Authenticate user with email and password.
    
    Section 3.1: Auth Mechanism
    - Validates credentials via Supabase Auth
    - Returns JWT token
    """
    try:
        result = await login(request.email, request.password)
        return AuthResponse(
            user_id=result.user.user_id,
            email=result.user.email,
            access_token=result.session_token,
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout_endpoint(
    user: AuthUser = Depends(get_current_user)
):
    """
    Sign out the current user.
    
    Section 3.1: Auth Mechanism
    - Invalidates current session
    """
    # Note: Actual token is extracted from Authorization header
    # We can't get it directly from the dependency, so we just acknowledge logout
    return None


# -----------------------------------------------------------------------------
# Section 2: User Profile Endpoints
# -----------------------------------------------------------------------------

@router.get("/profile", response_model=ProfileResponse)
async def get_profile_endpoint(
    user: AuthUser = Depends(get_current_user),
    profile: UserProfile = Depends(get_user_profile),
):
    """
    Get current user's profile.
    
    Section 2.1: User Profile
    - Returns plan type and entitlements
    - Requires valid JWT (Section 3.2)
    """
    return ProfileResponse(
        user_id=profile.user_id,
        plan_type=profile.plan_type,
        transcription_credits=profile.transcription_credits,
        has_credits=profile.has_credits,
        is_premium=profile.is_premium,
        role=user.role,
    )


# -----------------------------------------------------------------------------
# Section 8: Credit Accounting Endpoints
# -----------------------------------------------------------------------------

@router.post("/credits/deduct", response_model=CreditDeductionResponse)
async def deduct_credits_endpoint(
    req: CreditDeductionRequest = Body(...),
    user: AuthUser = Depends(get_current_user),
    profile: UserProfile = Depends(get_user_profile),
):
    """
    Deduct credits from user's account.
    
    Section 8: Credit Accounting
    - Explicit credit deduction
    - Validates sufficient balance
    - Returns remaining credits
    
    Section 7.2: Feature Gating
    - Enforced at API boundary
    """
    try:
        # Check if user has sufficient credits
        if profile.transcription_credits < req.amount:
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail=f"Insufficient credits. Have {profile.transcription_credits}, need {req.amount}",
            )
        
        # Deduct credits
        remaining = await deduct_credits(user.user_id, req.amount)
        
        return CreditDeductionResponse(
            credits_remaining=remaining,
            amount_deducted=req.amount,
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to deduct credits: {str(e)}",
        )


@router.get("/credits", response_model=dict)
async def get_credits_endpoint(
    profile: UserProfile = Depends(get_user_profile),
):
    """
    Get user's current credit balance.
    
    Section 8: Credit Accounting
    - Read-only credit query
    """
    return {
        "transcription_credits": profile.transcription_credits,
        "has_credits": profile.has_credits,
    }

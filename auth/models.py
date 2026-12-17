"""
Data models for authentication and user management.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal


@dataclass
class AuthUser:
    """
    Represents an authenticated user from Supabase Auth.
    """
    user_id: str  # UUID from auth.users
    email: str
    email_confirmed_at: datetime | None
    created_at: datetime
    role: Literal["user", "admin", "founder"] = "user"  # User role for authorization


@dataclass
class UserProfile:
    """
    Represents a user profile with billing/usage info.
    
    Schema matches user_profiles table:
    - user_id: UUID (FK to auth.users)
    - plan_type: 'free' | 'premium' | 'enterprise'
    - transcription_credits: int (remaining credits)
    - created_at: timestamp
    """
    user_id: str
    plan_type: Literal["free", "premium", "enterprise"]
    transcription_credits: int
    created_at: datetime
    
    @property
    def has_credits(self) -> bool:
        """Check if user has transcription credits remaining."""
        return self.transcription_credits > 0
    
    @property
    def is_premium(self) -> bool:
        """Check if user has premium or enterprise plan."""
        return self.plan_type in ("premium", "enterprise")

"""
Slice 12 — Stripe Configuration

Configuration settings for Stripe webhook integration.

Environment Variables:
- STRIPE_WEBHOOK_SECRET: Stripe webhook signing secret (whsec_...)
- STRIPE_WEBHOOK_TOLERANCE: Timestamp tolerance in seconds (default: 300)
- STRIPE_DEDUP_TTL_HOURS: Event deduplication TTL (default: 72)

Production Requirements:
- Must use environment variables (never hardcode secrets)
- Must use Redis for deduplication (not in-memory)
- Must enable logging for audit trail
"""

from pydantic_settings import BaseSettings
from typing import Optional


class StripeConfig(BaseSettings):
    """
    Stripe webhook configuration.
    
    Loads from environment variables with STRIPE_ prefix.
    """
    
    # Webhook Secret (REQUIRED)
    webhook_secret: str = "whsec_test_secret_replace_in_production"
    
    # Signature Verification
    webhook_tolerance_seconds: int = 300  # 5 minutes
    
    # Deduplication
    dedup_ttl_hours: int = 72  # 3 days
    dedup_backend: str = "memory"  # "memory" or "redis"
    
    # Redis Configuration (if using Redis deduplication)
    redis_url: Optional[str] = None
    redis_key_prefix: str = "stripe:event:"
    
    # Observability
    enable_webhook_logging: bool = True
    log_raw_payloads: bool = False  # ⚠️ Only enable for debugging (contains PII)
    
    class Config:
        env_prefix = "STRIPE_"
        env_file = ".env"
        case_sensitive = False
        extra = "ignore"  # Ignore extra environment variables


def get_stripe_config() -> StripeConfig:
    """
    Get Stripe configuration.
    
    Loads from environment variables.
    
    Returns:
        StripeConfig instance
    """
    return StripeConfig()


# Validation helpers
def validate_stripe_config(config: StripeConfig) -> list[str]:
    """
    Validate Stripe configuration.
    
    Returns:
        List of validation errors (empty if valid)
    """
    errors = []
    
    # Check webhook secret format
    if not config.webhook_secret.startswith("whsec_"):
        errors.append("webhook_secret must start with 'whsec_'")
    
    # Check tolerance is reasonable
    if config.webhook_tolerance_seconds < 60 or config.webhook_tolerance_seconds > 600:
        errors.append("webhook_tolerance_seconds should be between 60-600")
    
    # Check TTL is reasonable
    if config.dedup_ttl_hours < 24 or config.dedup_ttl_hours > 168:
        errors.append("dedup_ttl_hours should be between 24-168 (1-7 days)")
    
    # If using Redis, require redis_url
    if config.dedup_backend == "redis" and not config.redis_url:
        errors.append("redis_url required when dedup_backend=redis")
    
    return errors


# Example usage in routes.py:
# from backend_v2.api.billing_boundary.config import get_stripe_config
# config = get_stripe_config()
# verifier = StripeSignatureVerifier(
#     webhook_secret=config.webhook_secret,
#     timestamp_tolerance_seconds=config.webhook_tolerance_seconds,
# )

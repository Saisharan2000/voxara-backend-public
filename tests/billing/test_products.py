"""
Test product catalog for platform billing (Phase 5a.2).

Single source of truth for test product IDs across:
- Backend tests
- Mobile app tests
- App Store / Play Store configurations

Prevents product ID mismatches between systems.
"""
from enum import Enum
from typing import Dict


class TestProductId(str, Enum):
    """
    Canonical test product IDs.
    
    These IDs are used in tests and should match actual store configurations.
    """
    # Core subscription products (4)
    PRO_MONTHLY = "pro_monthly"
    PRO_YEARLY = "pro_yearly"
    BUSINESS_MONTHLY = "business_monthly"
    BUSINESS_YEARLY = "business_yearly"
    
    # Trial products (2)
    FREE_TRIAL_7_DAYS = "free_trial_7_days"
    FREE_TRIAL_30_DAYS = "free_trial_30_days"


# Platform-specific SKU mappings
TEST_PRODUCTS: Dict[str, Dict[TestProductId, str]] = {
    "android": {
        TestProductId.PRO_MONTHLY: "com.voicenotesai.pro.monthly",
        TestProductId.PRO_YEARLY: "com.voicenotesai.pro.yearly",
        TestProductId.BUSINESS_MONTHLY: "com.voicenotesai.business.monthly",
        TestProductId.BUSINESS_YEARLY: "com.voicenotesai.business.yearly",
        TestProductId.FREE_TRIAL_7_DAYS: "com.voicenotesai.trial.7days",
        TestProductId.FREE_TRIAL_30_DAYS: "com.voicenotesai.trial.30days",
    },
    "ios": {
        # iOS uses same SKU format as Android for consistency
        TestProductId.PRO_MONTHLY: "com.voicenotesai.pro.monthly",
        TestProductId.PRO_YEARLY: "com.voicenotesai.pro.yearly",
        TestProductId.BUSINESS_MONTHLY: "com.voicenotesai.business.monthly",
        TestProductId.BUSINESS_YEARLY: "com.voicenotesai.business.yearly",
        TestProductId.FREE_TRIAL_7_DAYS: "com.voicenotesai.trial.7days",
        TestProductId.FREE_TRIAL_30_DAYS: "com.voicenotesai.trial.30days",
    }
}


# Product → Plan mapping (backend business logic)
PRODUCT_TO_PLAN: Dict[TestProductId, str] = {
    TestProductId.PRO_MONTHLY: "PROFESSIONAL",
    TestProductId.PRO_YEARLY: "PROFESSIONAL",
    TestProductId.BUSINESS_MONTHLY: "POWER",  # Fixed: BUSINESS products map to POWER plan
    TestProductId.BUSINESS_YEARLY: "POWER",   # Fixed: BUSINESS products map to POWER plan
    TestProductId.FREE_TRIAL_7_DAYS: "PROFESSIONAL",  # Trial = Pro tier
    TestProductId.FREE_TRIAL_30_DAYS: "PROFESSIONAL",
}


# Product pricing (for display/documentation)
# NOTE: Prices shown are App Store/Play Store GROSS amounts (before 30% platform fee)
# Net revenue: Multiply by 0.70 to account for platform fees
# See PRICING_MODEL.md for profitability analysis
PRODUCT_PRICING: Dict[TestProductId, Dict[str, any]] = {
    TestProductId.PRO_MONTHLY: {
        "price_usd": 9.99,  # Gross (customer pays)
        "net_revenue_usd": 6.99,  # After 30% platform fee
        "billing_period": "1 month",
        "plan": "PROFESSIONAL",
        "credits_per_month": 500,  # Reduced from 600 for sustainability (see PRICING_MODEL.md)
    },
    TestProductId.PRO_YEARLY: {
        "price_usd": 99.99,
        "net_revenue_usd": 69.99,
        "billing_period": "1 year",
        "plan": "PROFESSIONAL",
        "credits_per_month": 500,  # Same monthly allocation as PRO_MONTHLY
        "discount": "17% vs monthly",
    },
    TestProductId.BUSINESS_MONTHLY: {
        "price_usd": 29.99,
        "net_revenue_usd": 20.99,
        "billing_period": "1 month",
        "plan": "POWER",  # Fixed: Maps to POWER (not BUSINESS)
        "credits_per_month": 1500,  # Reduced from 2000 for 48% margin
    },
    TestProductId.BUSINESS_YEARLY: {
        "price_usd": 299.99,
        "net_revenue_usd": 209.99,
        "billing_period": "1 year",
        "plan": "POWER",  # Fixed: Maps to POWER (not BUSINESS)
        "credits_per_month": 1500,
        "discount": "17% vs monthly",
    },
    TestProductId.FREE_TRIAL_7_DAYS: {
        "price_usd": 0.00,
        "net_revenue_usd": 0.00,
        "billing_period": "7 days",
        "plan": "PROFESSIONAL",
        "credits_per_month": 500,  # Pro tier allocation during trial
        "trial": True,
    },
    TestProductId.FREE_TRIAL_30_DAYS: {
        "price_usd": 0.00,
        "net_revenue_usd": 0.00,
        "billing_period": "30 days",
        "plan": "PROFESSIONAL",
        "credits_per_month": 500,
        "trial": True,
    },
}


def get_platform_sku(product_id: TestProductId, platform: str) -> str:
    """
    Get platform-specific SKU for a product.
    
    Args:
        product_id: Canonical product ID
        platform: "android" or "ios"
        
    Returns:
        Platform-specific SKU (e.g., "com.voicenotesai.pro.monthly")
    """
    return TEST_PRODUCTS[platform.lower()][product_id]


def get_plan_for_product(product_id: TestProductId) -> str:
    """
    Get plan tier for a product.
    
    Args:
        product_id: Canonical product ID
        
    Returns:
        Plan name (e.g., "PROFESSIONAL", "BUSINESS")
    """
    return PRODUCT_TO_PLAN[product_id]

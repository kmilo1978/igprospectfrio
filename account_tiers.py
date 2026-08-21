"""
Account Tier Configuration for Instagram Rate Limiting

Based on account age/maturity, different rate limits apply to maintain account health
and avoid Instagram's spam detection systems.
"""

from typing import Dict, Optional, Tuple
from dataclasses import dataclass


@dataclass
class AccountTier:
    """Rate limiting configuration for a specific account tier"""
    tier_id: str
    tier_name: str
    description: str
    age_range: str
    dm_per_day_min: int
    dm_per_day_max: int
    dm_per_hour_min: int
    dm_per_hour_max: int
    delay_min_seconds: int
    delay_max_seconds: int
    warmup_weeks: Tuple[int, int]  # (min_weeks, max_weeks)


# Account tier definitions based on Instagram account maturity
ACCOUNT_TIERS: Dict[str, AccountTier] = {
    "nueva": AccountTier(
        tier_id="nueva",
        tier_name="Nueva (< 1 mes)",
        description="Cuenta recién creada. Requiere mucho cuidado y calentamiento gradual.",
        age_range="0-1 mes",
        dm_per_day_min=10,
        dm_per_day_max=15,
        dm_per_hour_min=3,
        dm_per_hour_max=5,
        delay_min_seconds=300,
        delay_max_seconds=600,
        warmup_weeks=(3, 4)
    ),
    "crecimiento": AccountTier(
        tier_id="crecimiento",
        tier_name="En crecimiento (1-3 meses)",
        description="Cuenta con historial inicial. Puede aumentar gradualmente la actividad.",
        age_range="1-3 meses",
        dm_per_day_min=20,
        dm_per_day_max=30,
        dm_per_hour_min=5,
        dm_per_hour_max=8,
        delay_min_seconds=240,
        delay_max_seconds=300,
        warmup_weeks=(2, 2)
    ),
    "establecida": AccountTier(
        tier_id="establecida",
        tier_name="Establecida (3-6 meses)",
        description="Cuenta consolidada con buen historial. Límites moderados.",
        age_range="3-6 meses",
        dm_per_day_min=30,
        dm_per_day_max=40,
        dm_per_hour_min=8,
        dm_per_hour_max=10,
        delay_min_seconds=180,
        delay_max_seconds=240,
        warmup_weeks=(1, 1)
    ),
    "muy_establecida": AccountTier(
        tier_id="muy_establecida",
        tier_name="Muy establecida (> 6 meses)",
        description="Cuenta madura con historial sólido. Máxima capacidad de outreach.",
        age_range="> 6 meses",
        dm_per_day_min=40,
        dm_per_day_max=50,
        dm_per_hour_min=10,
        dm_per_hour_max=15,
        delay_min_seconds=180,
        delay_max_seconds=180,
        warmup_weeks=(1, 1)  # 3-5 days = ~1 week
    )
}


def get_tier(tier_id: str) -> Optional[AccountTier]:
    """
    Get account tier configuration by ID
    
    Args:
        tier_id: Tier identifier ('nueva', 'crecimiento', 'establecida', 'muy_establecida')
    
    Returns:
        AccountTier object or None if not found
    """
    return ACCOUNT_TIERS.get(tier_id)


def get_all_tiers() -> Dict[str, AccountTier]:
    """Get all available account tiers"""
    return ACCOUNT_TIERS.copy()


def get_tier_for_display(tier_id: str) -> Dict:
    """
    Get tier configuration formatted for UI display
    
    Args:
        tier_id: Tier identifier
    
    Returns:
        Dictionary with tier info for frontend
    """
    tier = get_tier(tier_id)
    if not tier:
        return {}
    
    return {
        "tier_id": tier.tier_id,
        "tier_name": tier.tier_name,
        "description": tier.description,
        "age_range": tier.age_range,
        "dm_per_day": f"{tier.dm_per_day_min}-{tier.dm_per_day_max}",
        "dm_per_hour": f"{tier.dm_per_hour_min}-{tier.dm_per_hour_max}",
        "delay_range": f"{tier.delay_min_seconds}-{tier.delay_max_seconds}s",
        "delay_range_minutes": f"{tier.delay_min_seconds // 60}-{tier.delay_max_seconds // 60} min",
        "warmup_weeks": f"{tier.warmup_weeks[0]}-{tier.warmup_weeks[1]} semanas" if tier.warmup_weeks[0] != tier.warmup_weeks[1] else f"{tier.warmup_weeks[0]} semana(s)"
    }


def get_tier_defaults(tier_id: str) -> Dict:
    """
    Get default rate limit values for a tier (using middle of range)
    
    Args:
        tier_id: Tier identifier
    
    Returns:
        Dictionary with dm_per_hour, dm_per_day, delay_min, delay_max
    """
    tier = get_tier(tier_id)
    if not tier:
        # Fallback to conservative defaults
        return {
            "dm_per_hour": 10,
            "dm_per_day": 40,
            "delay_min": 180,
            "delay_max": 300
        }
    
    # Use middle of range for defaults
    dm_per_hour = (tier.dm_per_hour_min + tier.dm_per_hour_max) // 2
    dm_per_day = (tier.dm_per_day_min + tier.dm_per_day_max) // 2
    
    return {
        "dm_per_hour": dm_per_hour,
        "dm_per_day": dm_per_day,
        "delay_min": tier.delay_min_seconds,
        "delay_max": tier.delay_max_seconds
    }


def get_tier_limits_for_api(tier_id: str) -> Dict:
    """
    Get tier limits as integers for API response
    
    Args:
        tier_id: Tier identifier
    
    Returns:
        Dictionary with min/max values for each limit
    """
    tier = get_tier(tier_id)
    if not tier:
        return {}
    
    return {
        "dm_per_hour_min": tier.dm_per_hour_min,
        "dm_per_hour_max": tier.dm_per_hour_max,
        "dm_per_day_min": tier.dm_per_day_min,
        "dm_per_day_max": tier.dm_per_day_max,
        "delay_min": tier.delay_min_seconds,
        "delay_max": tier.delay_max_seconds
    }


def validate_rate_limits(tier_id: str, dm_per_hour: int, dm_per_day: int, 
                         delay_min: int, delay_max: int) -> Tuple[bool, Optional[str]]:
    """
    Validate that provided rate limits are within safe range for the tier
    
    Args:
        tier_id: Tier identifier
        dm_per_hour: Hourly DM limit to validate
        dm_per_day: Daily DM limit to validate
        delay_min: Minimum delay between DMs
        delay_max: Maximum delay between DMs
    
    Returns:
        Tuple of (is_valid, error_message)
    """
    tier = get_tier(tier_id)
    if not tier:
        return False, f"Invalid tier: {tier_id}"
    
    errors = []
    
    if dm_per_hour < tier.dm_per_hour_min or dm_per_hour > tier.dm_per_hour_max:
        errors.append(f"DMs/hour should be {tier.dm_per_hour_min}-{tier.dm_per_hour_max} for this tier")
    
    if dm_per_day < tier.dm_per_day_min or dm_per_day > tier.dm_per_day_max:
        errors.append(f"DMs/day should be {tier.dm_per_day_min}-{tier.dm_per_day_max} for this tier")
    
    if delay_min < tier.delay_min_seconds:
        errors.append(f"Minimum delay should be at least {tier.delay_min_seconds}s for this tier")
    
    if delay_max > tier.delay_max_seconds:
        errors.append(f"Maximum delay should not exceed {tier.delay_max_seconds}s for this tier")
    
    if delay_min > delay_max:
        errors.append("Minimum delay cannot be greater than maximum delay")
    
    if errors:
        return False, "; ".join(errors)
    
    return True, None


# Tier selection helper for UI
TIER_CHOICES = [
    ("nueva", "Nueva (< 1 mes) - 10-15 DMs/día"),
    ("crecimiento", "En crecimiento (1-3 meses) - 20-30 DMs/día"),
    ("establecida", "Establecida (3-6 meses) - 30-40 DMs/día"),
    ("muy_establecida", "Muy establecida (> 6 meses) - 40-50 DMs/día")
]


if __name__ == "__main__":
    # Demo / testing
    print("Account Tier Configuration")
    print("=" * 60)
    
    for tier_id, tier in ACCOUNT_TIERS.items():
        print(f"\n{tier.tier_name}")
        print(f"  Description: {tier.description}")
        print(f"  Age range: {tier.age_range}")
        print(f"  DMs per day: {tier.dm_per_day_min}-{tier.dm_per_day_max}")
        print(f"  DMs per hour: {tier.dm_per_hour_min}-{tier.dm_per_hour_max}")
        print(f"  Delay: {tier.delay_min_seconds}-{tier.delay_max_seconds}s ({tier.delay_min_seconds//60}-{tier.delay_max_seconds//60} min)")
        print(f"  Warmup: {tier.warmup_weeks[0]}-{tier.warmup_weeks[1]} weeks")
        print(f"  Defaults: {get_tier_defaults(tier_id)}")

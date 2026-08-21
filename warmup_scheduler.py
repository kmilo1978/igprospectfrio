"""
Account Warmup Scheduler

Automatically schedules and manages warmup periods for new Instagram accounts.
Gradually increases rate limits over time to avoid detection and account restrictions.
"""

import os
import json
from datetime import datetime, timedelta
from typing import Dict, Optional, List, Tuple
from dataclasses import dataclass, asdict
import account_tiers as at


# Warmup state storage
WARMUP_STATE_FILE = "warmup_state.json"


@dataclass
class WarmupProgress:
    """Tracks warmup progress for an account"""
    username: str
    account_tier: str
    warmup_start_date: str  # ISO format
    warmup_end_date: str  # ISO format
    current_day: int
    total_days: int
    current_dm_per_hour: int
    current_dm_per_day: int
    current_delay_min: int
    current_delay_max: int
    is_active: bool
    completed: bool


def load_warmup_state() -> Dict[str, Dict]:
    """Load warmup state from file"""
    if not os.path.exists(WARMUP_STATE_FILE):
        return {}
    
    try:
        with open(WARMUP_STATE_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f"[!] Error loading warmup state: {e}")
        return {}


def save_warmup_state(state: Dict[str, Dict]):
    """Save warmup state to file"""
    try:
        with open(WARMUP_STATE_FILE, 'w', encoding='utf-8') as f:
            json.dump(state, f, indent=2)
    except Exception as e:
        print(f"[!] Error saving warmup state: {e}")


def start_warmup(username: str, account_tier: str, start_date: Optional[datetime] = None) -> WarmupProgress:
    """
    Start a warmup schedule for an account
    
    Args:
        username: Instagram username
        account_tier: Account tier (nueva, crecimiento, establecida, muy_establecida)
        start_date: Optional start date (defaults to today)
    
    Returns:
        WarmupProgress object
    """
    tier = at.get_tier(account_tier)
    if not tier:
        raise ValueError(f"Invalid account tier: {account_tier}")
    
    if start_date is None:
        start_date = datetime.utcnow()
    
    # Calculate warmup duration in days
    warmup_weeks = tier.warmup_weeks[0]  # Use minimum weeks
    warmup_days = warmup_weeks * 7
    end_date = start_date + timedelta(days=warmup_days)
    
    # Start with conservative limits (minimum of range)
    progress = WarmupProgress(
        username=username,
        account_tier=account_tier,
        warmup_start_date=start_date.isoformat(),
        warmup_end_date=end_date.isoformat(),
        current_day=0,
        total_days=warmup_days,
        current_dm_per_hour=tier.dm_per_hour_min,
        current_dm_per_day=tier.dm_per_day_min,
        current_delay_min=tier.delay_max_seconds,  # Start with maximum delay
        current_delay_max=tier.delay_max_seconds,
        is_active=True,
        completed=False
    )
    
    # Save to state
    state = load_warmup_state()
    state[username] = asdict(progress)
    save_warmup_state(state)
    
    return progress


def get_warmup_progress(username: str) -> Optional[WarmupProgress]:
    """
    Get current warmup progress for an account
    
    Args:
        username: Instagram username
    
    Returns:
        WarmupProgress object or None if not in warmup
    """
    state = load_warmup_state()
    
    if username not in state:
        return None
    
    progress_dict = state[username]
    return WarmupProgress(**progress_dict)


def update_warmup_progress(username: str) -> Optional[WarmupProgress]:
    """
    Update warmup progress based on current date
    
    Gradually increases rate limits from minimum to target over warmup period
    
    Args:
        username: Instagram username
    
    Returns:
        Updated WarmupProgress or None if not in warmup
    """
    progress = get_warmup_progress(username)
    if not progress or not progress.is_active or progress.completed:
        return progress
    
    tier = at.get_tier(progress.account_tier)
    if not tier:
        return progress
    
    # Calculate days elapsed
    start_date = datetime.fromisoformat(progress.warmup_start_date)
    now = datetime.utcnow()
    days_elapsed = (now - start_date).days
    
    # Update current day
    progress.current_day = min(days_elapsed, progress.total_days)
    
    # Calculate progress percentage (0.0 to 1.0)
    progress_pct = min(days_elapsed / progress.total_days, 1.0) if progress.total_days > 0 else 1.0
    
    # Gradually increase from min to target (middle of range)
    target_dm_hour = (tier.dm_per_hour_min + tier.dm_per_hour_max) // 2
    target_dm_day = (tier.dm_per_day_min + tier.dm_per_day_max) // 2
    
    # Linear interpolation
    progress.current_dm_per_hour = int(tier.dm_per_hour_min + (target_dm_hour - tier.dm_per_hour_min) * progress_pct)
    progress.current_dm_per_day = int(tier.dm_per_day_min + (target_dm_day - tier.dm_per_day_min) * progress_pct)
    
    # Delay decreases over time (start high, end at target)
    target_delay = tier.delay_min_seconds
    progress.current_delay_min = int(tier.delay_max_seconds - (tier.delay_max_seconds - target_delay) * progress_pct)
    progress.current_delay_max = progress.current_delay_min + int((tier.delay_max_seconds - tier.delay_min_seconds) * 0.2)
    
    # Check if warmup is complete
    if days_elapsed >= progress.total_days:
        progress.completed = True
        progress.is_active = False
        # Set to target values
        progress.current_dm_per_hour = target_dm_hour
        progress.current_dm_per_day = target_dm_day
        progress.current_delay_min = tier.delay_min_seconds
        progress.current_delay_max = tier.delay_max_seconds
    
    # Save updated state
    state = load_warmup_state()
    state[username] = asdict(progress)
    save_warmup_state(state)
    
    return progress


def get_recommended_limits(username: str, account_tier: str) -> Dict:
    """
    Get recommended rate limits for an account
    
    If account is in warmup, returns warmup-adjusted limits
    Otherwise, returns tier defaults
    
    Args:
        username: Instagram username
        account_tier: Account tier
    
    Returns:
        Dictionary with dm_per_hour, dm_per_day, delay_min, delay_max
    """
    # Check if account is in warmup
    progress = get_warmup_progress(username)
    
    if progress and progress.is_active and not progress.completed:
        # Update and use warmup limits
        progress = update_warmup_progress(username)
        return {
            "dm_per_hour": progress.current_dm_per_hour,
            "dm_per_day": progress.current_dm_per_day,
            "delay_min": progress.current_delay_min,
            "delay_max": progress.current_delay_max,
            "in_warmup": True,
            "warmup_day": progress.current_day,
            "warmup_total_days": progress.total_days
        }
    
    # Not in warmup - use tier defaults
    return at.get_tier_defaults(account_tier)


def cancel_warmup(username: str) -> bool:
    """
    Cancel an active warmup schedule
    
    Args:
        username: Instagram username
    
    Returns:
        True if cancelled, False if not found
    """
    state = load_warmup_state()
    
    if username not in state:
        return False
    
    del state[username]
    save_warmup_state(state)
    return True


def complete_warmup_early(username: str) -> bool:
    """
    Mark warmup as completed early
    
    Args:
        username: Instagram username
    
    Returns:
        True if completed, False if not found
    """
    progress = get_warmup_progress(username)
    if not progress:
        return False
    
    progress.completed = True
    progress.is_active = False
    
    # Set to target values
    tier = at.get_tier(progress.account_tier)
    if tier:
        progress.current_dm_per_hour = (tier.dm_per_hour_min + tier.dm_per_hour_max) // 2
        progress.current_dm_per_day = (tier.dm_per_day_min + tier.dm_per_day_max) // 2
        progress.current_delay_min = tier.delay_min_seconds
        progress.current_delay_max = tier.delay_max_seconds
    
    state = load_warmup_state()
    state[username] = asdict(progress)
    save_warmup_state(state)
    
    return True


def list_active_warmups() -> List[WarmupProgress]:
    """
    List all accounts currently in warmup
    
    Returns:
        List of WarmupProgress objects
    """
    state = load_warmup_state()
    active = []
    
    for username, data in state.items():
        progress = WarmupProgress(**data)
        if progress.is_active and not progress.completed:
            active.append(progress)
    
    return active


def get_warmup_schedule_display(username: str) -> Dict:
    """
    Get warmup schedule formatted for display
    
    Args:
        username: Instagram username
    
    Returns:
        Dictionary with display-ready warmup info
    """
    progress = get_warmup_progress(username)
    
    if not progress:
        return {
            "in_warmup": False,
            "message": "No active warmup schedule"
        }
    
    if progress.completed:
        return {
            "in_warmup": False,
            "completed": True,
            "message": f"Warmup completed on {progress.warmup_end_date}"
        }
    
    start_date = datetime.fromisoformat(progress.warmup_start_date)
    end_date = datetime.fromisoformat(progress.warmup_end_date)
    
    return {
        "in_warmup": True,
        "account_tier": progress.account_tier,
        "current_day": progress.current_day,
        "total_days": progress.total_days,
        "days_remaining": progress.total_days - progress.current_day,
        "start_date": start_date.strftime("%Y-%m-%d"),
        "end_date": end_date.strftime("%Y-%m-%d"),
        "progress_pct": round((progress.current_day / progress.total_days) * 100, 1) if progress.total_days > 0 else 100,
        "current_limits": {
            "dm_per_hour": progress.current_dm_per_hour,
            "dm_per_day": progress.current_dm_per_day,
            "delay_min": progress.current_delay_min,
            "delay_max": progress.current_delay_max
        }
    }


if __name__ == "__main__":
    # Demo / testing
    print("Warmup Scheduler Demo")
    print("=" * 60)
    
    # Start a warmup for a new account
    print("\nStarting warmup for test_user (nueva tier)...")
    progress = start_warmup("test_user", "nueva")
    print(f"  Warmup started: {progress.warmup_start_date}")
    print(f"  Duration: {progress.total_days} days")
    print(f"  End date: {progress.warmup_end_date}")
    print(f"  Initial limits: {progress.current_dm_per_hour}/hr, {progress.current_dm_per_day}/day")
    
    # Get recommended limits
    limits = get_recommended_limits("test_user", "nueva")
    print(f"\nCurrent recommended limits: {limits}")
    
    # List active warmups
    active = list_active_warmups()
    print(f"\nActive warmups: {len(active)}")
    for w in active:
        print(f"  - {w.username}: Day {w.current_day}/{w.total_days}")

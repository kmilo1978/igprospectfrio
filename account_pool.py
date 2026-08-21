"""
Account Pool & Rotation System

Manages multiple Instagram accounts for outreach rotation.
When one account hits its rate limit, automatically switches to the next available account.
Each account respects its own tier-based rate limits and cooldown periods.
"""

import os
import json
import time
from datetime import datetime, timedelta
from typing import Dict, Optional, List, Tuple
from dataclasses import dataclass, asdict, field
import account_tiers as at
import warmup_scheduler as ws


# Pool state storage
ACCOUNT_POOL_FILE = "account_pool.json"


@dataclass
class PoolAccount:
    """Represents a single account in the rotation pool"""
    username: str
    password: str
    account_tier: str
    is_active: bool = True
    dm_sent_today: int = 0
    dm_sent_this_hour: int = 0
    last_dm_time: Optional[str] = None  # ISO format
    last_hour_reset: Optional[str] = None  # ISO format
    last_day_reset: Optional[str] = None  # ISO format
    cooldown_until: Optional[str] = None  # ISO format - if rate limited
    total_dm_sent: int = 0
    notes: str = ""


@dataclass
class AccountPool:
    """Pool of accounts for rotation"""
    accounts: Dict[str, Dict] = field(default_factory=dict)
    current_account_index: int = 0
    rotation_order: List[str] = field(default_factory=list)
    created_at: str = ""
    last_rotation: Optional[str] = None


def load_pool() -> Dict:
    """Load account pool from file"""
    if not os.path.exists(ACCOUNT_POOL_FILE):
        return {
            "accounts": {},
            "current_account_index": 0,
            "rotation_order": [],
            "created_at": datetime.utcnow().isoformat(),
            "last_rotation": None
        }

    try:
        with open(ACCOUNT_POOL_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f"[!] Error loading account pool: {e}")
        return {
            "accounts": {},
            "current_account_index": 0,
            "rotation_order": [],
            "created_at": datetime.utcnow().isoformat(),
            "last_rotation": None
        }


def save_pool(pool: Dict):
    """Save account pool to file"""
    try:
        with open(ACCOUNT_POOL_FILE, 'w', encoding='utf-8') as f:
            json.dump(pool, f, indent=2)
    except Exception as e:
        print(f"[!] Error saving account pool: {e}")


def add_account(username: str, password: str, account_tier: str, notes: str = "") -> bool:
    """
    Add an account to the rotation pool
    
    Args:
        username: Instagram username
        password: Instagram password
        account_tier: Account tier (nueva, crecimiento, establecida, muy_establecida)
        notes: Optional notes about this account
    
    Returns:
        True if added successfully
    """
    tier = at.get_tier(account_tier)
    if not tier:
        print(f"[!] Invalid tier: {account_tier}")
        return False

    pool = load_pool()

    if username in pool["accounts"]:
        print(f"[!] Account {username} already exists in pool")
        return False

    account = PoolAccount(
        username=username,
        password=password,
        account_tier=account_tier,
        is_active=True,
        last_day_reset=datetime.utcnow().isoformat(),
        last_hour_reset=datetime.utcnow().isoformat(),
        notes=notes
    )

    pool["accounts"][username] = asdict(account)
    pool["rotation_order"].append(username)

    save_pool(pool)
    print(f"[+] Account {username} added to pool (tier: {account_tier})")
    return True


def remove_account(username: str) -> bool:
    """
    Remove an account from the pool
    
    Args:
        username: Instagram username to remove
    
    Returns:
        True if removed
    """
    pool = load_pool()

    if username not in pool["accounts"]:
        return False

    del pool["accounts"][username]
    if username in pool["rotation_order"]:
        pool["rotation_order"].remove(username)

    # Adjust index if needed
    if pool["current_account_index"] >= len(pool["rotation_order"]):
        pool["current_account_index"] = 0

    save_pool(pool)
    print(f"[-] Account {username} removed from pool")
    return True


def enable_account(username: str) -> bool:
    """Enable an account in the pool"""
    pool = load_pool()
    if username not in pool["accounts"]:
        return False
    pool["accounts"][username]["is_active"] = True
    save_pool(pool)
    return True


def disable_account(username: str) -> bool:
    """Disable an account in the pool (skip during rotation)"""
    pool = load_pool()
    if username not in pool["accounts"]:
        return False
    pool["accounts"][username]["is_active"] = False
    save_pool(pool)
    return True


def _reset_counters_if_needed(account: Dict) -> Dict:
    """Reset hourly/daily counters if time has passed"""
    now = datetime.utcnow()

    # Reset hourly counter
    if account.get("last_hour_reset"):
        last_hour = datetime.fromisoformat(account["last_hour_reset"])
        if (now - last_hour).total_seconds() >= 3600:
            account["dm_sent_this_hour"] = 0
            account["last_hour_reset"] = now.isoformat()
    else:
        account["last_hour_reset"] = now.isoformat()

    # Reset daily counter
    if account.get("last_day_reset"):
        last_day = datetime.fromisoformat(account["last_day_reset"])
        if (now - last_day).total_seconds() >= 86400:
            account["dm_sent_today"] = 0
            account["last_day_reset"] = now.isoformat()
    else:
        account["last_day_reset"] = now.isoformat()

    return account


def _is_account_available(account: Dict) -> bool:
    """Check if an account can send more DMs right now"""
    if not account.get("is_active", True):
        return False

    # Check cooldown
    if account.get("cooldown_until"):
        cooldown_end = datetime.fromisoformat(account["cooldown_until"])
        if datetime.utcnow() < cooldown_end:
            return False
        else:
            # Cooldown expired, clear it
            account["cooldown_until"] = None

    # Reset counters
    account = _reset_counters_if_needed(account)

    # Check tier limits
    tier = at.get_tier(account.get("account_tier", "nueva"))
    if not tier:
        return False

    # Check warmup limits if applicable
    limits = ws.get_recommended_limits(account["username"], account["account_tier"])
    max_hour = limits.get("dm_per_hour", tier.dm_per_hour_max)
    max_day = limits.get("dm_per_day", tier.dm_per_day_max)

    if account["dm_sent_this_hour"] >= max_hour:
        return False

    if account["dm_sent_today"] >= max_day:
        return False

    return True


def get_next_available_account() -> Optional[Dict]:
    """
    Get the next available account in the rotation
    
    Cycles through accounts in order, skipping those that are:
    - Disabled
    - In cooldown
    - At their hourly/daily limit
    
    Returns:
        Account dict with credentials, or None if all accounts exhausted
    """
    pool = load_pool()

    if not pool["rotation_order"]:
        return None

    total_accounts = len(pool["rotation_order"])
    start_index = pool["current_account_index"]
    checked = 0

    while checked < total_accounts:
        idx = (start_index + checked) % total_accounts
        username = pool["rotation_order"][idx]
        account = pool["accounts"].get(username)

        if not account:
            checked += 1
            continue

        # Reset counters and check availability
        account = _reset_counters_if_needed(account)
        pool["accounts"][username] = account

        if _is_account_available(account):
            # Found available account
            pool["current_account_index"] = idx
            pool["last_rotation"] = datetime.utcnow().isoformat()
            save_pool(pool)

            return {
                "username": account["username"],
                "password": account["password"],
                "account_tier": account["account_tier"],
                "dm_sent_today": account["dm_sent_today"],
                "dm_sent_this_hour": account["dm_sent_this_hour"]
            }

        checked += 1

    # All accounts exhausted
    save_pool(pool)
    return None


def record_dm_sent(username: str, success: bool = True):
    """
    Record that a DM was sent from an account
    
    Args:
        username: Account that sent the DM
        success: Whether the DM was sent successfully
    """
    pool = load_pool()

    if username not in pool["accounts"]:
        return

    account = pool["accounts"][username]
    account = _reset_counters_if_needed(account)

    if success:
        account["dm_sent_today"] += 1
        account["dm_sent_this_hour"] += 1
        account["total_dm_sent"] += 1
        account["last_dm_time"] = datetime.utcnow().isoformat()

    pool["accounts"][username] = account
    save_pool(pool)


def set_cooldown(username: str, hours: float = 1.0, reason: str = ""):
    """
    Put an account in cooldown (e.g., after rate limit detection)
    
    Args:
        username: Account to put in cooldown
        hours: Hours to wait before using again
        reason: Reason for cooldown
    """
    pool = load_pool()

    if username not in pool["accounts"]:
        return

    cooldown_end = datetime.utcnow() + timedelta(hours=hours)
    pool["accounts"][username]["cooldown_until"] = cooldown_end.isoformat()

    if reason:
        pool["accounts"][username]["notes"] = f"Cooldown: {reason} (until {cooldown_end.strftime('%H:%M')})"

    save_pool(pool)
    print(f"[!] Account {username} in cooldown for {hours}h: {reason}")


def get_delay_for_account(username: str) -> Tuple[int, int]:
    """
    Get the appropriate delay range for an account
    
    Args:
        username: Account username
    
    Returns:
        Tuple of (delay_min, delay_max) in seconds
    """
    pool = load_pool()

    if username not in pool["accounts"]:
        return (180, 300)  # Default safe delay

    account = pool["accounts"][username]
    account_tier = account.get("account_tier", "nueva")

    # Check warmup
    limits = ws.get_recommended_limits(username, account_tier)
    return (limits.get("delay_min", 180), limits.get("delay_max", 300))


def get_pool_status() -> Dict:
    """
    Get complete pool status for display
    
    Returns:
        Dictionary with pool status info
    """
    pool = load_pool()
    status = {
        "total_accounts": len(pool["accounts"]),
        "active_accounts": 0,
        "available_now": 0,
        "in_cooldown": 0,
        "at_daily_limit": 0,
        "at_hourly_limit": 0,
        "total_dm_today": 0,
        "accounts": []
    }

    for username, account in pool["accounts"].items():
        account = _reset_counters_if_needed(account)
        pool["accounts"][username] = account

        tier = at.get_tier(account.get("account_tier", "nueva"))
        limits = ws.get_recommended_limits(username, account.get("account_tier", "nueva"))
        max_hour = limits.get("dm_per_hour", 10)
        max_day = limits.get("dm_per_day", 40)

        is_available = _is_account_available(account)
        in_cooldown = False
        at_hourly = False
        at_daily = False

        if account.get("cooldown_until"):
            cooldown_end = datetime.fromisoformat(account["cooldown_until"])
            if datetime.utcnow() < cooldown_end:
                in_cooldown = True

        if account["dm_sent_this_hour"] >= max_hour:
            at_hourly = True

        if account["dm_sent_today"] >= max_day:
            at_daily = True

        account_status = {
            "username": username,
            "account_tier": account.get("account_tier"),
            "is_active": account.get("is_active", True),
            "dm_sent_today": account.get("dm_sent_today", 0),
            "dm_sent_this_hour": account.get("dm_sent_this_hour", 0),
            "max_dm_hour": max_hour,
            "max_dm_day": max_day,
            "total_dm_sent": account.get("total_dm_sent", 0),
            "is_available": is_available,
            "in_cooldown": in_cooldown,
            "cooldown_until": account.get("cooldown_until"),
            "at_hourly_limit": at_hourly,
            "at_daily_limit": at_daily,
            "last_dm_time": account.get("last_dm_time"),
            "notes": account.get("notes", "")
        }

        status["accounts"].append(account_status)
        status["total_dm_today"] += account.get("dm_sent_today", 0)

        if account.get("is_active", True):
            status["active_accounts"] += 1
        if is_available:
            status["available_now"] += 1
        if in_cooldown:
            status["in_cooldown"] += 1
        if at_daily:
            status["at_daily_limit"] += 1
        if at_hourly:
            status["at_hourly_limit"] += 1

    save_pool(pool)
    return status


def get_pool_capacity() -> Dict:
    """
    Calculate total remaining capacity across all accounts
    
    Returns:
        Dict with remaining_today, remaining_this_hour
    """
    pool = load_pool()
    remaining_day = 0
    remaining_hour = 0

    for username, account in pool["accounts"].items():
        if not account.get("is_active", True):
            continue

        account = _reset_counters_if_needed(account)
        limits = ws.get_recommended_limits(username, account.get("account_tier", "nueva"))
        max_hour = limits.get("dm_per_hour", 10)
        max_day = limits.get("dm_per_day", 40)

        remaining_day += max(0, max_day - account.get("dm_sent_today", 0))
        remaining_hour += max(0, max_hour - account.get("dm_sent_this_hour", 0))

    return {
        "remaining_today": remaining_day,
        "remaining_this_hour": remaining_hour
    }


def rotate_to_next() -> Optional[str]:
    """
    Force rotation to next account in order
    
    Returns:
        Username of new current account, or None
    """
    pool = load_pool()

    if not pool["rotation_order"]:
        return None

    pool["current_account_index"] = (pool["current_account_index"] + 1) % len(pool["rotation_order"])
    pool["last_rotation"] = datetime.utcnow().isoformat()
    save_pool(pool)

    return pool["rotation_order"][pool["current_account_index"]]


def list_accounts() -> List[Dict]:
    """List all accounts in the pool with basic info"""
    pool = load_pool()
    accounts = []

    for username in pool["rotation_order"]:
        account = pool["accounts"].get(username, {})
        accounts.append({
            "username": username,
            "account_tier": account.get("account_tier", "unknown"),
            "is_active": account.get("is_active", True),
            "total_dm_sent": account.get("total_dm_sent", 0),
            "notes": account.get("notes", "")
        })

    return accounts


if __name__ == "__main__":
    print("Account Pool Manager - Demo")
    print("=" * 60)

    # Demo: Add test accounts
    print("\nAdding test accounts...")
    add_account("cuenta_nueva_1", "pass123", "nueva", "Test account 1")
    add_account("cuenta_crec_2", "pass456", "crecimiento", "Test account 2")
    add_account("cuenta_estab_3", "pass789", "establecida", "Test account 3")

    # Show pool status
    status = get_pool_status()
    print(f"\nPool Status:")
    print(f"  Total accounts: {status['total_accounts']}")
    print(f"  Available now: {status['available_now']}")

    # Get next available
    next_acc = get_next_available_account()
    if next_acc:
        print(f"\nNext available: {next_acc['username']} (tier: {next_acc['account_tier']})")

    # Show capacity
    capacity = get_pool_capacity()
    print(f"\nPool capacity:")
    print(f"  Remaining today: {capacity['remaining_today']} DMs")
    print(f"  Remaining this hour: {capacity['remaining_this_hour']} DMs")

    # Cleanup demo
    remove_account("cuenta_nueva_1")
    remove_account("cuenta_crec_2")
    remove_account("cuenta_estab_3")
    print("\nDemo accounts removed.")

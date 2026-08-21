#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Send DMs to artists from CSV file with account tier-based rate limiting"""

import sys
import os
import time
import pandas as pd
import re
import random
import argparse

# Fix Windows console encoding issues
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

from instagram_client import InstagramClient
import account_tiers as at
import warmup_scheduler as ws
import account_pool as ap

def extract_username_from_url(instagram_url):
    """Extract Instagram username from URL or handle"""
    if pd.isna(instagram_url) or not instagram_url:
        return None

    # Remove trailing slashes
    instagram_url = instagram_url.strip().rstrip('/')

    # Extract username from URL patterns
    # https://www.instagram.com/username/
    # https://instagram.com/username
    # @username
    # username

    patterns = [
        r'instagram\.com/([^/\?]+)',  # From URL
        r'@([a-zA-Z0-9._]+)',          # From @mention
        r'^([a-zA-Z0-9._]+)$'          # Plain username
    ]

    for pattern in patterns:
        match = re.search(pattern, instagram_url)
        if match:
            return match.group(1)

    return None

def send_bulk_from_csv(csv_file, message_file, account_tier=None, start_row=1, 
                        dm_per_hour=None, dm_per_day=None, delay_min=None, delay_max=None):
    """
    Send DMs to all artists in CSV with Instagram accounts
    
    Args:
        csv_file: Path to CSV file with Instagram usernames
        message_file: Path to message template file
        account_tier: Account tier (nueva, crecimiento, establecida, muy_establecida)
        start_row: Row to start from (1-indexed)
        dm_per_hour: Override DMs per hour limit
        dm_per_day: Override DMs per day limit
        delay_min: Override minimum delay between DMs
        delay_max: Override maximum delay between DMs
    """

    # Get Instagram username from env or prompt
    instagram_username = os.getenv('INSTAGRAM_USERNAME')
    if not instagram_username:
        print("[!] INSTAGRAM_USERNAME not set in environment")
        return

    # Determine rate limits based on account tier and warmup status
    if account_tier:
        tier = at.get_tier(account_tier)
        if not tier:
            print(f"[!] Invalid account tier: {account_tier}")
            print(f"[*] Valid tiers: nueva, crecimiento, establecida, muy_establecida")
            return
        
        # Check for warmup schedule
        warmup_limits = ws.get_recommended_limits(instagram_username, account_tier)
        
        if warmup_limits.get('in_warmup'):
            print(f"[*] Account is in warmup (Day {warmup_limits['warmup_day']}/{warmup_limits['warmup_total_days']})")
            recommended_dm_hour = warmup_limits['dm_per_hour']
            recommended_dm_day = warmup_limits['dm_per_day']
            recommended_delay_min = warmup_limits['delay_min']
            recommended_delay_max = warmup_limits['delay_max']
        else:
            tier_defaults = at.get_tier_defaults(account_tier)
            recommended_dm_hour = tier_defaults['dm_per_hour']
            recommended_dm_day = tier_defaults['dm_per_day']
            recommended_delay_min = tier_defaults['delay_min']
            recommended_delay_max = tier_defaults['delay_max']
        
        # Use overrides if provided, otherwise use recommended
        final_dm_per_hour = dm_per_hour if dm_per_hour else recommended_dm_hour
        final_dm_per_day = dm_per_day if dm_per_day else recommended_dm_day
        final_delay_min = delay_min if delay_min else recommended_delay_min
        final_delay_max = delay_max if delay_max else recommended_delay_max
        
        print(f"[*] Account tier: {tier.tier_name}")
        print(f"[*] Rate limits: {final_dm_per_hour}/hr, {final_dm_per_day}/day")
        print(f"[*] Delay range: {final_delay_min}-{final_delay_max}s")
        
        # Validate against tier
        is_valid, validation_msg = at.validate_rate_limits(
            account_tier, final_dm_per_hour, final_dm_per_day, 
            final_delay_min, final_delay_max
        )
        if not is_valid:
            print(f"[!] Warning: {validation_msg}")
    else:
        # Use defaults from environment or hardcoded
        final_dm_per_hour = dm_per_hour if dm_per_hour else int(os.getenv('DM_PER_HOUR', 40))
        final_dm_per_day = dm_per_day if dm_per_day else int(os.getenv('DM_PER_DAY', 150))
        final_delay_min = delay_min if delay_min else int(os.getenv('DELAY_BETWEEN_DMS', 180))
        final_delay_max = delay_max if delay_max else final_delay_min + 60
        
        print(f"[*] Using default rate limits: {final_dm_per_hour}/hr, {final_dm_per_day}/day")
        print(f"[!] Tip: Use --tier to specify account age for optimized limits")

    # Read message template
    try:
        with open(message_file, 'r', encoding='utf-8') as f:
            message = f.read().strip()
    except FileNotFoundError:
        print(f"[!] Message file not found: {message_file}")
        return

    print(f"[*] Message to send:")
    print("-" * 60)
    print(message)
    print("-" * 60)
    print()

    # Read CSV file
    try:
        df = pd.read_csv(csv_file)
    except FileNotFoundError:
        print(f"[!] CSV file not found: {csv_file}")
        return

    print(f"[*] Loaded {len(df)} entries from CSV")

    # Extract Instagram usernames
    usernames = []
    for idx, row in df.iterrows():
        # Skip rows before the start row
        if idx + 1 < start_row:
            continue

        if 'instagram' in df.columns and pd.notna(row['instagram']):
            username = extract_username_from_url(row['instagram'])
            if username:
                artist_name = row['name'] if 'name' in df.columns else username
                usernames.append({
                    'username': username,
                    'artist_name': artist_name,
                    'row_num': idx + 1
                })

    print(f"[*] Found {len(usernames)} artists with Instagram accounts\n")

    # Initialize Instagram client
    client = InstagramClient()
    if not client.login():
        print("[!] Login failed")
        return

    # Override client rate limits with tier-based limits
    client.dm_per_hour = final_dm_per_hour
    client.dm_per_day = final_dm_per_day

    print(f"\n[*] Starting to send DMs...\n")

    # Send DMs
    sent_count = 0
    failed_count = 0
    skipped_count = 0
    hour_count = 0
    day_count = 0
    hour_start = time.time()
    day_start = time.time()

    for i, artist in enumerate(usernames, 1):
        # Check hourly limit
        elapsed_hour = time.time() - hour_start
        if elapsed_hour >= 3600:
            hour_count = 0
            hour_start = time.time()
        
        if hour_count >= final_dm_per_hour:
            wait_time = 3600 - elapsed_hour
            print(f"\n[*] Hourly limit reached. Waiting {int(wait_time/60)} minutes...")
            time.sleep(wait_time)
            hour_count = 0
            hour_start = time.time()
        
        # Check daily limit
        elapsed_day = time.time() - day_start
        if elapsed_day >= 86400:
            day_count = 0
            day_start = time.time()
        
        if day_count >= final_dm_per_day:
            wait_time = 86400 - elapsed_day
            print(f"\n[*] Daily limit reached. Waiting {int(wait_time/3600)} hours...")
            time.sleep(wait_time)
            day_count = 0
            day_start = time.time()

        username = artist['username']
        artist_name = artist['artist_name']

        # Randomize delay for this DM within range
        delay = random.randint(final_delay_min, final_delay_max)
        client.delay_between_dms = delay

        print(f"[{i}/{len(usernames)}] {artist_name} (@{username})...", end=' ', flush=True)

        try:
            success, msg = client.send_dm(username, message)

            if success:
                sent_count += 1
                hour_count += 1
                day_count += 1
                print("[+] Sent")
            else:
                # Check if it's a rate limit
                if "rate limit" in msg.lower() or "wait" in msg.lower():
                    print(f"[!] Rate limited")
                    print(f"\n[!] Rate limit reached. Stopping.")
                    print(f"[*] Progress: {sent_count}/{len(usernames)} sent before rate limit")
                    break
                else:
                    failed_count += 1
                    print(f"[!] Failed: {msg}")
        except Exception as e:
            failed_count += 1
            print(f"[!] Error: {str(e)}")
            continue

    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"Total artists: {len(usernames)}")
    print(f"Successfully sent: {sent_count}")
    print(f"Failed: {failed_count}")
    print(f"Remaining: {len(usernames) - sent_count - failed_count}")
    print("=" * 60)

def send_bulk_with_rotation(csv_file, message_file, start_row=1):
    """
    Send DMs using account rotation from the account pool.
    
    Automatically rotates between accounts when one hits its limit.
    Each account respects its own tier and warmup limits.
    
    Args:
        csv_file: Path to CSV file
        message_file: Path to message template
        start_row: Row to start from
    """
    # Check pool has accounts
    pool_status = ap.get_pool_status()
    if pool_status["total_accounts"] == 0:
        print("[!] No accounts in pool. Add accounts first:")
        print("    Use the web dashboard or API: POST /api/pool/add")
        return

    print(f"[*] Account Pool: {pool_status['total_accounts']} accounts, {pool_status['available_now']} available")
    
    capacity = ap.get_pool_capacity()
    print(f"[*] Pool capacity: {capacity['remaining_today']} DMs remaining today, {capacity['remaining_this_hour']}/hr")

    # Read message template
    try:
        with open(message_file, 'r', encoding='utf-8') as f:
            message = f.read().strip()
    except FileNotFoundError:
        print(f"[!] Message file not found: {message_file}")
        return

    print(f"[*] Message to send:")
    print("-" * 60)
    print(message)
    print("-" * 60)

    # Read CSV file
    try:
        df = pd.read_csv(csv_file)
    except FileNotFoundError:
        print(f"[!] CSV file not found: {csv_file}")
        return

    print(f"[*] Loaded {len(df)} entries from CSV")

    # Extract usernames
    usernames = []
    for idx, row in df.iterrows():
        if idx + 1 < start_row:
            continue
        if 'instagram' in df.columns and pd.notna(row['instagram']):
            username = extract_username_from_url(row['instagram'])
            if username:
                artist_name = row['name'] if 'name' in df.columns else username
                usernames.append({
                    'username': username,
                    'artist_name': artist_name,
                    'row_num': idx + 1
                })

    print(f"[*] Found {len(usernames)} contacts with Instagram accounts")
    print(f"[*] Mode: ACCOUNT ROTATION")
    print()

    # Send DMs with rotation
    sent_count = 0
    failed_count = 0
    current_client = None
    current_account = None
    accounts_used = set()

    for i, artist in enumerate(usernames, 1):
        # Get next available account
        next_account = ap.get_next_available_account()

        if not next_account:
            print(f"\n[!] All accounts exhausted (at their limits).")
            print(f"[*] Try again later when cooldowns/limits reset.")
            break

        # Switch client if account changed
        if current_account is None or next_account["username"] != current_account["username"]:
            if current_account:
                print(f"\n[*] Rotating: {current_account['username']} -> {next_account['username']}")

            current_account = next_account
            accounts_used.add(current_account["username"])

            # Login with new account
            print(f"[*] Logging in as {current_account['username']} (tier: {current_account['account_tier']})...")
            current_client = InstagramClient()
            current_client.username = current_account["username"]
            current_client.password = current_account["password"]

            if not current_client.login():
                print(f"[!] Login failed for {current_account['username']}. Putting in cooldown.")
                ap.set_cooldown(current_account["username"], hours=1.0, reason="Login failed")
                current_account = None
                continue

        # Get delay for this account
        delay_min, delay_max = ap.get_delay_for_account(current_account["username"])
        delay = random.randint(delay_min, delay_max)
        current_client.delay_between_dms = delay

        target_username = artist['username']
        artist_name = artist['artist_name']

        print(f"[{i}/{len(usernames)}] [{current_account['username']}] {artist_name} (@{target_username})...", end=' ', flush=True)

        try:
            success, msg = current_client.send_dm(target_username, message)

            if success:
                sent_count += 1
                ap.record_dm_sent(current_account["username"], success=True)
                print("[+] Sent")
            else:
                if "rate limit" in msg.lower() or "wait" in msg.lower():
                    print(f"[!] Rate limited")
                    ap.set_cooldown(current_account["username"], hours=1.0, reason="Rate limited by Instagram")
                    current_account = None  # Force rotation on next iteration
                else:
                    failed_count += 1
                    ap.record_dm_sent(current_account["username"], success=False)
                    print(f"[!] Failed: {msg}")
        except Exception as e:
            failed_count += 1
            print(f"[!] Error: {str(e)}")
            continue

    # Summary
    print("\n" + "=" * 60)
    print("ROTATION SUMMARY")
    print("=" * 60)
    print(f"Total contacts: {len(usernames)}")
    print(f"Successfully sent: {sent_count}")
    print(f"Failed: {failed_count}")
    print(f"Remaining: {len(usernames) - sent_count - failed_count}")
    print(f"Accounts used: {len(accounts_used)} ({', '.join(accounts_used)})")
    print("=" * 60)

    # Final pool status
    final_status = ap.get_pool_status()
    print(f"\nPool status after run:")
    print(f"  Total DMs today (all accounts): {final_status['total_dm_today']}")
    print(f"  Accounts still available: {final_status['available_now']}")
    print(f"  Accounts in cooldown: {final_status['in_cooldown']}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Send bulk DMs from CSV file with smart rate limiting')
    parser.add_argument('csv_file', help='Path to CSV file with Instagram usernames')
    parser.add_argument('message_file', help='Path to message template file')
    parser.add_argument('--tier', '-t', choices=['nueva', 'crecimiento', 'establecida', 'muy_establecida'],
                        help='Account tier based on age (determines safe rate limits)')
    parser.add_argument('--start-row', '-s', type=int, default=1,
                        help='Row to start from (1-indexed, default: 1)')
    parser.add_argument('--dm-per-hour', type=int, help='Override DMs per hour limit')
    parser.add_argument('--dm-per-day', type=int, help='Override DMs per day limit')
    parser.add_argument('--delay-min', type=int, help='Override minimum delay (seconds)')
    parser.add_argument('--delay-max', type=int, help='Override maximum delay (seconds)')
    parser.add_argument('--start-warmup', action='store_true',
                        help='Start a warmup schedule for this account')
    parser.add_argument('--rotate-accounts', '-r', action='store_true',
                        help='Use account pool rotation (sends from multiple accounts)')
    
    args = parser.parse_args()
    
    # Rotation mode
    if args.rotate_accounts:
        send_bulk_with_rotation(
            args.csv_file,
            args.message_file,
            start_row=args.start_row
        )
        sys.exit(0)
    
    # Start warmup if requested
    if args.start_warmup and args.tier:
        instagram_username = os.getenv('INSTAGRAM_USERNAME')
        if instagram_username:
            print(f"[*] Starting warmup schedule for {instagram_username}...")
            progress = ws.start_warmup(instagram_username, args.tier)
            print(f"[*] Warmup started: {progress.total_days} days")
            print(f"[*] End date: {progress.warmup_end_date}")
        else:
            print("[!] INSTAGRAM_USERNAME not set - cannot start warmup")
    
    send_bulk_from_csv(
        args.csv_file,
        args.message_file,
        account_tier=args.tier,
        start_row=args.start_row,
        dm_per_hour=args.dm_per_hour,
        dm_per_day=args.dm_per_day,
        delay_min=args.delay_min,
        delay_max=args.delay_max
    )

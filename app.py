#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Flask web dashboard for Instagram message tracking"""

from flask import Flask, render_template, request, jsonify, Response
from instagrapi import Client
from datetime import datetime
import sys
import pandas as pd
import io
import re
import threading
import time
from queue import Queue
import random
import gspread
from google.oauth2.service_account import Credentials
from google.auth.exceptions import GoogleAuthError
import json
import os
import campaign_manager as cm
import google_drive_client as gdc
import variable_substitution as vs
import campaign_tracking as ct
import account_tiers as at
import warmup_scheduler as ws
import account_pool as ap
import sequence_manager as sm
import link_shortener as ls

# Fix Windows console encoding
if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

app = Flask(__name__)

# Global campaign state
campaign_state = {
    'status': 'Not Started',  # Not Started, Running, Paused, Stopped, Completed
    'total': 0,
    'sent': 0,
    'success': 0,
    'failed': 0,
    'current_target': None,
    'logs': [],
    'thread': None,
    'stop_flag': False,
    'pause_flag': False
}

def normalize_username(raw_value):
    """Return a cleaned Instagram username from @mentions or profile URLs.

    - Accepts values like "@user", "https://instagram.com/user", "instagram.com/user/".
    - Strips spaces, queries, fragments, and lowercases.
    - Keeps only valid Instagram username characters [a-z0-9._].
    """
    try:
        if raw_value is None:
            return ''
        value = str(raw_value).strip().strip('"\'')
        if not value:
            return ''

        value_lower = value.lower()

        # Remove leading @ if present
        if value_lower.startswith('@'):
            candidate = value_lower[1:]
        else:
            candidate = value_lower

        # If looks like a URL, extract path segment
        if 'instagram.com' in candidate:
            from urllib.parse import urlparse
            parsed = urlparse(candidate if candidate.startswith('http') else f'https://{candidate}')
            path = parsed.path or ''
            segments = [seg for seg in path.split('/') if seg]
            # Reserved non-username segments that may appear in links
            reserved = {'reel', 'reels', 'p', 'tv', 'stories', 'explore', 'accounts', 'about', 'privacy', 'policies'}
            username_seg = ''
            for seg in segments:
                if seg not in reserved:
                    username_seg = seg
                    break
            candidate = username_seg

        # Keep only allowed instagram username chars
        candidate = re.sub(r'[^a-z0-9._]', '', candidate)
        return candidate
    except Exception:
        return ''

def extract_sheet_id_from_url(url):
    """Extract Google Sheets ID from URL"""
    try:
        # Pattern: https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit...
        match = re.search(r'/spreadsheets/d/([a-zA-Z0-9-_]+)', url)
        if match:
            return match.group(1)
        return None
    except Exception:
        return None

def get_google_sheets_client():
    """Initialize and return authenticated Google Sheets client"""
    try:
        # Check if credentials file exists
        creds_file = 'google_credentials.json'
        if not os.path.exists(creds_file):
            raise Exception(f'Google credentials file not found: {creds_file}')

        # Define the scope
        scope = [
            'https://spreadsheets.google.com/feeds',
            'https://www.googleapis.com/auth/drive'
        ]

        # Authenticate using service account
        credentials = Credentials.from_service_account_file(creds_file, scopes=scope)
        client = gspread.authorize(credentials)
        return client
    except Exception as e:
        raise Exception(f'Failed to authenticate with Google Sheets: {str(e)}')

def read_usernames_from_sheet(sheet_url):
    """Read Instagram usernames from Google Sheet

    Args:
        sheet_url: Google Sheets URL

    Returns:
        List of usernames
    """
    try:
        # Extract sheet ID
        sheet_id = extract_sheet_id_from_url(sheet_url)
        if not sheet_id:
            raise Exception('Invalid Google Sheets URL')

        # Get authenticated client
        client = get_google_sheets_client()

        # Open the spreadsheet
        spreadsheet = client.open_by_key(sheet_id)
        worksheet = spreadsheet.get_worksheet(0)  # Get first sheet

        # Get all records as list of dicts
        records = worksheet.get_all_records()

        # Convert to DataFrame for easier processing
        df = pd.DataFrame(records)

        if len(df.columns) == 0 or len(df) == 0:
            raise Exception('Sheet is empty')

        # Find instagram column (case-insensitive)
        instagram_col = None
        for col in df.columns:
            if 'instagram' in str(col).lower():
                instagram_col = col
                break

        if not instagram_col:
            raise Exception(f'Sheet must have an "instagram" column. Found columns: {list(df.columns)}')

        # Extract and normalize usernames
        usernames_series = df[instagram_col].dropna().astype(str)
        usernames_list = [u for u in (normalize_username(x) for x in usernames_series.tolist()) if u]

        return usernames_list
    except Exception as e:
        raise Exception(f'Error reading from Google Sheet: {str(e)}')

def read_contacts_from_sheet(sheet_url):
    """Read full contact data from Google Sheet (for campaigns with variables)

    Args:
        sheet_url: Google Sheets URL

    Returns:
        pandas DataFrame with all contact data
    """
    try:
        # Extract sheet ID
        sheet_id = extract_sheet_id_from_url(sheet_url)
        if not sheet_id:
            raise Exception('Invalid Google Sheets URL')

        # Get authenticated client
        client = get_google_sheets_client()

        # Open the spreadsheet
        spreadsheet = client.open_by_key(sheet_id)
        worksheet = spreadsheet.get_worksheet(0)  # Get first sheet

        # Get all records as list of dicts
        records = worksheet.get_all_records()

        # Convert to DataFrame
        df = pd.DataFrame(records)

        if len(df.columns) == 0 or len(df) == 0:
            raise Exception('Sheet is empty')

        return df
    except Exception as e:
        raise Exception(f'Error reading from Google Sheet: {str(e)}')

def update_google_sheet(sheet_url_or_id, results):
    """Update Google Sheet with tracking results

    Args:
        sheet_url_or_id: Google Sheets URL or file_id
        results: List of tracking results
    """
    try:
        # Determine if this is a file_id or URL
        is_file_id = 'docs.google.com' not in sheet_url_or_id

        if is_file_id:
            # Check if file is actually a Google Sheet (only Sheets can be updated)
            metadata = gdc.get_file_metadata(sheet_url_or_id)
            if metadata['mimeType'] != 'application/vnd.google-apps.spreadsheet':
                raise Exception('Can only update Google Sheets files. CSV/Excel files are read-only.')
            sheet_id = sheet_url_or_id
        else:
            # Extract sheet ID from URL
            sheet_id = extract_sheet_id_from_url(sheet_url_or_id)
            if not sheet_id:
                raise Exception('Invalid Google Sheets URL')

        # Get authenticated client
        client = get_google_sheets_client()

        # Open the spreadsheet
        spreadsheet = client.open_by_key(sheet_id)
        worksheet = spreadsheet.get_worksheet(0)  # Get first sheet

        # Get all records
        records = worksheet.get_all_records()
        df = pd.DataFrame(records)

        # Find instagram column
        instagram_col = None
        for col in df.columns:
            if 'instagram' in str(col).lower():
                instagram_col = col
                break

        if not instagram_col:
            raise Exception('Sheet must have an "instagram" column')

        # Create a mapping of username to tracking result
        results_map = {}
        for result in results:
            username = result.get('username', '').lower()
            results_map[username] = result

        # Find the latest tracking status column
        import campaign_tracking as ct
        tracking_cols = ct.get_tracking_status_columns(df)

        if tracking_cols:
            # Use the latest tracking status column
            latest_tracking_col = tracking_cols[-1]
        else:
            # No tracking columns exist - create "Tracking Status 1"
            latest_tracking_col = "Tracking Status 1"
            df[latest_tracking_col] = ''

        # Define statuses that should not be overwritten by automated tracking
        protected_statuses = ['replied', 'not delivered', 'do not contact', 'not available']

        # Update each row with tracking results (status only)
        for idx, row in df.iterrows():
            username = normalize_username(row[instagram_col])
            if username in results_map:
                # Check if current value is a protected status
                current_value = str(row.get(latest_tracking_col, '')).strip().lower()
                if current_value in protected_statuses:
                    # Skip update - preserve manually set status
                    continue

                result = results_map[username]
                df.at[idx, latest_tracking_col] = result.get('status', '')

        # Clear the worksheet and write updated data
        worksheet.clear()

        # Write headers
        headers = df.columns.tolist()
        worksheet.append_row(headers)

        # Write data rows
        for _, row in df.iterrows():
            worksheet.append_row(row.tolist())

        return True
    except Exception as e:
        raise Exception(f'Error updating Google Sheet: {str(e)}')

def check_message_status(username, password, target_usernames, twofa_code=None):
    """
    Track message status for multiple users

    Args:
        username: Instagram username
        password: Instagram password
        target_usernames: List of usernames to track (comma-separated string)
        twofa_code: Optional 2FA verification code

    Returns:
        List of dicts with tracking results
    """
    try:
        # Use username-specific session file
        session_file = f'session_{username}.json'

        # Login to Instagram
        client = Client()

        # Try to load existing session
        try:
            client.load_settings(session_file)
            if twofa_code:
                client.login(username, password, verification_code=twofa_code)
            else:
                client.login(username, password)
        except:
            # Fresh login if session doesn't exist
            if twofa_code:
                client.login(username, password, verification_code=twofa_code)
            else:
                client.login(username, password)
            client.dump_settings(session_file)

        # Fetch threads with fallback amounts
        threads = []
        for amount in [500, 100, 50, 20]:
            try:
                threads = client.direct_threads(amount=amount)
                break  # Success, exit loop
            except Exception as e:
                if amount == 20:  # Last attempt failed
                    # Try without specifying amount
                    try:
                        threads = client.direct_threads()
                        break
                    except Exception as e2:
                        return {'success': False, 'error': f'Failed to fetch threads after multiple attempts: {str(e2)}'}

        # Create username to thread mapping
        username_to_thread = {}
        for thread in threads:
            try:
                if hasattr(thread, 'users') and thread.users:
                    for user in thread.users:
                        try:
                            if hasattr(user, 'username') and user.username:
                                username_to_thread[user.username.lower()] = thread
                        except (AttributeError, IndexError, TypeError) as e:
                            # Skip problematic users
                            continue
            except (AttributeError, IndexError, TypeError) as e:
                # Skip problematic threads
                continue

        # Parse target usernames
        usernames_list = []
        for raw in target_usernames.split(','):
            cleaned = normalize_username(raw)
            if cleaned:
                usernames_list.append(cleaned)

        results = []

        for target_username in usernames_list:
            try:
                if not target_username:
                    continue

                thread = username_to_thread.get(target_username)

                if not thread:
                    results.append({
                        'username': target_username,
                        'status': 'Thread Not Found',
                        'timestamp': None,
                        'reply_text': None
                    })
                    continue

                # Check if thread has messages
                if not hasattr(thread, 'messages') or not thread.messages:
                    results.append({
                        'username': target_username,
                        'status': 'No Messages Found',
                        'timestamp': None,
                        'reply_text': None
                    })
                    continue

                # Check if there's ANY reply from the other user
                reply_text = None
                reply_time = None
                has_reply = False

                for msg in thread.messages:
                    try:
                        # Must be from the other party (not from us)
                        if str(msg.user_id) != str(client.user_id):
                            has_reply = True
                            reply_text = msg.text if hasattr(msg, 'text') and msg.text else '[Media/Reaction/Voice]'
                            reply_time = msg.timestamp
                            break  # Found a reply, use the most recent one
                    except (AttributeError, IndexError) as e:
                        # Skip problematic messages
                        continue

                if has_reply:
                    # They replied - status is "Replied"
                    results.append({
                        'username': target_username,
                        'status': 'Replied',
                        'timestamp': reply_time.strftime('%Y-%m-%d %H:%M:%S') if reply_time else None,
                        'reply_text': reply_text[:100] if reply_text else None
                    })
                    continue

                # No reply found - check if our last message was seen
                our_last_message = None
                for msg in thread.messages:
                    try:
                        if str(msg.user_id) == str(client.user_id):
                            our_last_message = msg
                            break
                    except (AttributeError, IndexError):
                        continue

                if not our_last_message:
                    results.append({
                        'username': target_username,
                        'status': 'No Messages Found',
                        'timestamp': None,
                        'reply_text': None
                    })
                    continue

                # Check if our last message was seen
                is_seen = False
                seen_time = None

                if hasattr(thread, 'last_seen_at') and thread.last_seen_at:
                    try:
                        # Get the other user's ID
                        other_user_id = None
                        if hasattr(thread, 'users') and thread.users:
                            for user in thread.users:
                                try:
                                    if str(user.pk) != str(client.user_id):
                                        other_user_id = str(user.pk)
                                        break
                                except (AttributeError, IndexError):
                                    continue

                        if other_user_id and other_user_id in thread.last_seen_at:
                            our_msg_timestamp = int(our_last_message.timestamp.timestamp() * 1000000)
                            their_last_seen = thread.last_seen_at[other_user_id]

                            # Handle both dict and object formats for timestamp
                            if isinstance(their_last_seen, dict) and 'timestamp' in their_last_seen:
                                their_seen_timestamp = int(their_last_seen['timestamp'])
                                if their_seen_timestamp >= our_msg_timestamp:
                                    is_seen = True
                                    seen_time = datetime.fromtimestamp(their_seen_timestamp / 1000000)
                            elif hasattr(their_last_seen, 'timestamp'):
                                their_seen_timestamp = int(their_last_seen.timestamp.timestamp() * 1000000)
                                if their_seen_timestamp >= our_msg_timestamp:
                                    is_seen = True
                                    seen_time = their_last_seen.timestamp
                    except (AttributeError, IndexError, KeyError, TypeError):
                        # If we can't determine seen status, default to Not Seen
                        pass

                # Determine status based on seen status
                if is_seen:
                    status = 'Seen'
                    timestamp = seen_time
                else:
                    status = 'Not Seen'
                    timestamp = None

                results.append({
                    'username': target_username,
                    'status': status,
                    'timestamp': timestamp.strftime('%Y-%m-%d %H:%M:%S') if timestamp else None,
                    'reply_text': None
                })
            except Exception as e:
                # If anything goes wrong with this username, add error result
                results.append({
                    'username': target_username,
                    'status': f'Error: {str(e)}',
                    'timestamp': None,
                    'reply_text': None
                })

        return {'success': True, 'results': results}

    except Exception as e:
        import traceback
        error_trace = traceback.format_exc()
        # Log to file for debugging
        with open('error_trace.txt', 'w') as f:
            f.write(error_trace)
        return {'success': False, 'error': f'{str(e)} (see error_trace.txt for details)'}

def add_log(message, log_type='info'):
    """Add a log entry to the campaign state"""
    global campaign_state
    campaign_state['logs'].append({
        'message': message,
        'type': log_type,
        'timestamp': datetime.now().strftime('%H:%M:%S')
    })
    # Keep only last 100 logs
    if len(campaign_state['logs']) > 100:
        campaign_state['logs'] = campaign_state['logs'][-100:]

def run_outreach_campaign(username, password, usernames, message, dm_per_hour, dm_per_day, delay_min, delay_max, twofa_code=None, account_tier=None):
    """Background thread for running outreach campaign"""
    global campaign_state

    # Log account tier info if provided
    if account_tier:
        tier_info = at.get_tier_for_display(account_tier)
        add_log(f"Account tier: {tier_info.get('tier_name', account_tier)}", "info")

    try:
        # Initialize tracking results collection
        tracking_results = []

        # Use username-specific session file
        session_file = f'session_{username}.json'

        # Login using saved session if available
        add_log(f'Logging in as {username}...', 'info')
        client = Client()

        # Try to load existing session
        try:
            client.load_settings(session_file)
            if twofa_code:
                client.login(username, password, verification_code=twofa_code)
            else:
                client.login(username, password)
            add_log('Login successful using saved session!', 'success')
        except:
            # Fresh login if session doesn't exist
            if twofa_code:
                client.login(username, password, verification_code=twofa_code)
            else:
                client.login(username, password)
            client.dump_settings(session_file)
            add_log('Login successful!', 'success')

        # Prepare campaign tracking if in campaign mode
        contacts_df_with_plan = None
        if campaign_state.get('campaign') and campaign_state.get('contacts_df') is not None:
            campaign_data = campaign_state['campaign']
            contacts_df = campaign_state['contacts_df']

            # Check if tracking status columns exist - if so, update them first
            tracking_cols = ct.get_tracking_status_columns(contacts_df)
            if tracking_cols:
                add_log(f'Found {len(tracking_cols)} tracking status column(s). Updating with latest message statuses...', 'info')

                # Get all usernames to check status for
                instagram_col = None
                for col in contacts_df.columns:
                    if 'instagram' in col.lower():
                        instagram_col = col
                        break

                if instagram_col:
                    usernames_to_check = [normalize_username(x) for x in contacts_df[instagram_col].dropna().astype(str)]
                    usernames_to_check = [u for u in usernames_to_check if u]

                    if usernames_to_check:
                        # Check latest message status for all contacts
                        target_usernames_str = ','.join(usernames_to_check)

                        try:
                            # Use the check_message_status function
                            status_result = check_message_status(username, password, target_usernames_str, twofa_code)

                            if status_result.get('success') and status_result.get('results'):
                                # Get the latest tracking column number
                                latest_tracking_num = len(tracking_cols)

                                # Update results with proper message number
                                updated_results = []
                                for result in status_result['results']:
                                    updated_results.append({
                                        'username': result['username'],
                                        'message_number': latest_tracking_num,
                                        'status': result['status']
                                    })

                                # Update sheet with latest statuses
                                sheet_url = campaign_state.get('sheet_url')
                                if sheet_url:
                                    is_file_id = 'docs.google.com' not in sheet_url
                                    ct.update_sheet_with_tracking_status(
                                        sheet_url,
                                        updated_results,
                                        is_file_id=is_file_id
                                    )

                                    # Reload contacts_df with updated tracking statuses
                                    if is_file_id:
                                        import google_drive_client as gdc
                                        contacts_df = gdc.get_file_as_dataframe(sheet_url)
                                    else:
                                        contacts_df = read_contacts_from_sheet(sheet_url)

                                    campaign_state['contacts_df'] = contacts_df
                                    add_log('✓ Tracking statuses updated with latest message statuses', 'success')
                        except Exception as e:
                            add_log(f'Warning: Could not update tracking statuses: {str(e)}', 'warning')

            # Get outreach plan with tracking status analysis
            add_log('Analyzing tracking statuses to determine follow-up sequence...', 'info')
            contacts_df_with_plan = ct.get_contact_outreach_plan(
                contacts_df,
                len(campaign_data['messages'])
            )

            # Count how many will be skipped
            skip_count = contacts_df_with_plan['should_skip'].sum()
            if skip_count > 0:
                add_log(f'Will skip {skip_count} contacts based on previous tracking statuses', 'warning')

        campaign_state['status'] = 'Running'
        campaign_state['total'] = len(usernames)

        hour_start = time.time()
        day_start = time.time()
        hour_count = 0
        day_count = 0

        for idx, target_username in enumerate(usernames):
            # Check stop flag
            if campaign_state['stop_flag']:
                add_log('Campaign stopped by user', 'warning')
                campaign_state['status'] = 'Stopped'
                break

            # Check pause flag
            while campaign_state['pause_flag']:
                campaign_state['status'] = 'Paused'
                time.sleep(1)
                if campaign_state['stop_flag']:
                    add_log('Campaign stopped by user', 'warning')
                    campaign_state['status'] = 'Stopped'
                    return

            campaign_state['status'] = 'Running'
            campaign_state['current_target'] = target_username

            # Check rate limits
            current_time = time.time()

            # Reset hourly counter
            if current_time - hour_start >= 3600:
                hour_start = current_time
                hour_count = 0

            # Reset daily counter
            if current_time - day_start >= 86400:
                day_start = current_time
                day_count = 0

            # Check if we've hit hourly limit
            if hour_count >= dm_per_hour:
                wait_time = 3600 - (current_time - hour_start)
                add_log(f'Hourly limit reached. Waiting {int(wait_time)}s...', 'warning')
                time.sleep(wait_time)
                hour_start = time.time()
                hour_count = 0

            # Check if we've hit daily limit
            if day_count >= dm_per_day:
                wait_time = 86400 - (current_time - day_start)
                add_log(f'Daily limit reached. Waiting {int(wait_time)}s...', 'warning')
                time.sleep(wait_time)
                day_start = time.time()
                day_count = 0

            # Send DM
            try:
                # Determine message to send and check if should skip
                send_message = message  # Default to single message mode
                message_number = 1  # Default message number
                should_skip = False
                skip_reason = None

                # Check if using campaign mode with tracking
                if campaign_state.get('campaign') and contacts_df_with_plan is not None:
                    campaign_data = campaign_state['campaign']
                    contacts_df = campaign_state.get('contacts_df')
                    var_mapping = campaign_state.get('variable_mapping')

                    # Find contact in the outreach plan
                    instagram_col = None
                    for col in contacts_df.columns:
                        if 'instagram' in col.lower():
                            instagram_col = col
                            break

                    if instagram_col:
                        # Get the contact's row from the plan
                        contact_plan_row = contacts_df_with_plan[contacts_df_with_plan[instagram_col].astype(str).apply(
                            lambda x: normalize_username(x) == target_username
                        )]

                        if not contact_plan_row.empty:
                            contact_plan = contact_plan_row.iloc[0]
                            should_skip = contact_plan['should_skip']
                            skip_reason = contact_plan['skip_reason']
                            message_number = int(contact_plan['next_message_number'])

                            # Skip if needed
                            if should_skip:
                                add_log(f'[{idx+1}/{len(usernames)}] Skipping @{target_username}: {skip_reason}', 'warning')
                                campaign_state['sent'] += 1
                                continue

                            # Get the appropriate message based on message_number
                            if message_number <= len(campaign_data['messages']):
                                target_message = campaign_data['messages'][message_number - 1]
                                send_message = target_message['body']

                                add_log(f'[{idx+1}/{len(usernames)}] Sending message {message_number} to @{target_username}...', 'info')

                                # Substitute variables if we have contact data and mapping
                                if contacts_df is not None and var_mapping:
                                    contact_row = contacts_df[contacts_df[instagram_col].astype(str).apply(
                                        lambda x: normalize_username(x) == target_username
                                    )]

                                    if not contact_row.empty:
                                        contact_data = contact_row.iloc[0].to_dict()
                                        send_message = vs.substitute_variables(send_message, contact_data, var_mapping)
                            else:
                                # Should have been caught by skip logic, but handle anyway
                                add_log(f'[{idx+1}/{len(usernames)}] Skipping @{target_username}: All messages already sent', 'warning')
                                campaign_state['sent'] += 1
                                continue
                else:
                    # Single message mode (non-campaign)
                    add_log(f'[{idx+1}/{len(usernames)}] Sending to @{target_username}...', 'info')

                # Get user ID
                user_id = client.user_id_from_username(target_username)

                # Send message
                client.direct_send(send_message, [user_id])

                campaign_state['sent'] += 1
                campaign_state['success'] += 1
                hour_count += 1
                day_count += 1

                # Track result for campaign mode and update sheet immediately
                if campaign_state.get('campaign'):
                    tracking_result = {
                        'username': target_username,
                        'message_number': message_number,
                        'status': 'sent'  # Initial status
                    }
                    tracking_results.append(tracking_result)

                    # Update sheet immediately after each send
                    sheet_url = campaign_state.get('sheet_url')
                    if sheet_url:
                        try:
                            is_file_id = 'docs.google.com' not in sheet_url
                            ct.update_sheet_with_tracking_status(
                                sheet_url,
                                [tracking_result],  # Single result
                                is_file_id=is_file_id
                            )
                        except Exception as e:
                            add_log(f'Warning: Could not update tracking for @{target_username}: {str(e)}', 'warning')

                add_log(f'✓ Sent to @{target_username}', 'success')

                # Delay before next message with randomization
                if idx < len(usernames) - 1:  # Don't delay after last message
                    actual_delay = random.randint(delay_min, delay_max)
                    add_log(f'Waiting {actual_delay}s before next DM...', 'info')
                    time.sleep(actual_delay)

            except Exception as e:
                campaign_state['sent'] += 1
                campaign_state['failed'] += 1

                # Track failed send for campaign mode and update sheet immediately
                if campaign_state.get('campaign'):
                    tracking_result = {
                        'username': target_username,
                        'message_number': message_number,
                        'status': 'not delivered'
                    }
                    tracking_results.append(tracking_result)

                    # Update sheet immediately after failure
                    sheet_url = campaign_state.get('sheet_url')
                    if sheet_url:
                        try:
                            is_file_id = 'docs.google.com' not in sheet_url
                            ct.update_sheet_with_tracking_status(
                                sheet_url,
                                [tracking_result],  # Single result
                                is_file_id=is_file_id
                            )
                        except Exception as update_error:
                            add_log(f'Warning: Could not update tracking for @{target_username}: {str(update_error)}', 'warning')

                add_log(f'✗ Failed to send to @{target_username}: {str(e)}', 'error')

        # Campaign completed
        if campaign_state['status'] != 'Stopped':
            campaign_state['status'] = 'Completed'
            add_log('Campaign completed!', 'success')
            # Note: Sheet is already updated after each message send

    except Exception as e:
        add_log(f'Campaign error: {str(e)}', 'error')
        campaign_state['status'] = 'Stopped'
    finally:
        campaign_state['current_target'] = None

@app.route('/')
def index():
    return render_template('dashboard.html')

@app.route('/outreach')
def outreach():
    return render_template('outreach.html')

@app.route('/track', methods=['POST'])
def track():
    try:
        sheet_url = None
        twofa_code = None

        # Check if file upload or form data
        if 'file' in request.files:
            # File upload mode
            file = request.files['file']
            username = request.form.get('username')
            password = request.form.get('password')
            twofa_code = request.form.get('twofa_code')

            # Validate inputs
            if not all([username, password, file]):
                return jsonify({'success': False, 'error': 'Username, password, and file are required'})

            # Parse file
            try:
                filename = file.filename.lower()
                if filename.endswith('.csv'):
                    # Try multiple encodings
                    raw_data = file.stream.read()
                    for encoding in ['utf-8', 'latin-1', 'cp1252', 'iso-8859-1']:
                        try:
                            df = pd.read_csv(io.StringIO(raw_data.decode(encoding)))
                            break
                        except (UnicodeDecodeError, UnicodeError):
                            continue
                    else:
                        return jsonify({'success': False, 'error': 'Unable to decode CSV file. Please save as UTF-8.'})
                elif filename.endswith(('.xlsx', '.xls')):
                    df = pd.read_excel(file.stream)
                else:
                    return jsonify({'success': False, 'error': 'Unsupported file format. Use CSV or Excel.'})

                # Extract usernames from 'instagram' column
                if len(df.columns) == 0:
                    return jsonify({'success': False, 'error': 'File is empty'})

                # Check if 'instagram' column exists (case-insensitive)
                # Clean column names: strip BOM, whitespace, and special characters
                cleaned_columns = []
                for col in df.columns:
                    # Remove BOM, zero-width spaces, and strip whitespace
                    cleaned = str(col).strip().replace('\ufeff', '').replace('\u200b', '').replace('\ufffe', '')
                    cleaned_columns.append(cleaned)
                df.columns = cleaned_columns

                instagram_col = None
                for col in df.columns:
                    if 'instagram' in col.lower():
                        instagram_col = col
                        break

                if not instagram_col:
                    return jsonify({'success': False, 'error': f'File must have an "instagram" column. Found columns: {list(df.columns)}'})

                # Get usernames from instagram column
                usernames_series = df[instagram_col].dropna().astype(str)
                usernames_list = [u for u in (normalize_username(x) for x in usernames_series.tolist()) if u]
                target_usernames = ','.join(usernames_list)

            except Exception as e:
                return jsonify({'success': False, 'error': f'Error parsing file: {str(e)}'})

        else:
            # JSON mode - check for Google Sheets or manual entry
            data = request.json
            username = data.get('username')
            password = data.get('password')
            target_usernames = data.get('target_usernames')
            sheet_url = data.get('sheet_url')
            twofa_code = data.get('twofa_code')

            # Validate inputs
            if not all([username, password]):
                return jsonify({'success': False, 'error': 'Username and password are required'})

            # Google Sheets mode
            if sheet_url:
                # Determine if this is a Google Drive file_id or a Google Sheets URL
                is_file_id = 'docs.google.com' not in sheet_url

                try:
                    if is_file_id:
                        # Google Drive file_id - use google_drive_client to read file
                        df = gdc.get_file_as_dataframe(sheet_url)

                        # Extract usernames
                        instagram_col = None
                        for col in df.columns:
                            if 'instagram' in col.lower():
                                instagram_col = col
                                break

                        if not instagram_col:
                            return jsonify({'success': False, 'error': f'File must have an "instagram" column. Found columns: {list(df.columns)}'})

                        usernames_series = df[instagram_col].dropna().astype(str)
                        usernames_list = [u for u in (normalize_username(x) for x in usernames_series.tolist()) if u]
                        target_usernames = ','.join(usernames_list)
                    else:
                        # Google Sheets URL - use existing function
                        usernames_list = read_usernames_from_sheet(sheet_url)
                        target_usernames = ','.join(usernames_list)
                except Exception as e:
                    return jsonify({'success': False, 'error': str(e)})
            elif not target_usernames:
                return jsonify({'success': False, 'error': 'Either target usernames or Google Sheets URL is required'})

        # Track messages
        result = check_message_status(username, password, target_usernames, twofa_code)

        # If using Google Sheets, update the sheet with results
        if sheet_url and result.get('success'):
            try:
                update_google_sheet(sheet_url, result.get('results', []))
            except Exception as e:
                # Don't fail the whole request if sheet update fails
                result['sheet_update_error'] = str(e)

        return jsonify(result)

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@app.route('/export', methods=['POST'])
def export_csv():
    try:
        twofa_code = None

        # Determine input method similar to /track
        if 'file' in request.files:
            file = request.files['file']
            username = request.form.get('username')
            password = request.form.get('password')
            twofa_code = request.form.get('twofa_code')

            if not all([username, password, file]):
                return Response('Username, password, and file are required', status=400, mimetype='text/plain')

            try:
                filename = file.filename.lower()
                if filename.endswith('.csv'):
                    # Try multiple encodings
                    raw_data = file.stream.read()
                    for encoding in ['utf-8', 'latin-1', 'cp1252', 'iso-8859-1']:
                        try:
                            df = pd.read_csv(io.StringIO(raw_data.decode(encoding)))
                            break
                        except (UnicodeDecodeError, UnicodeError):
                            continue
                    else:
                        return Response('Unable to decode CSV file. Please save as UTF-8.', status=400, mimetype='text/plain')
                elif filename.endswith(('.xlsx', '.xls')):
                    df = pd.read_excel(file.stream)
                else:
                    return Response('Unsupported file format. Use CSV or Excel.', status=400, mimetype='text/plain')

                if len(df.columns) == 0:
                    return Response('File is empty', status=400, mimetype='text/plain')

                # Check if 'instagram' column exists (case-insensitive)
                # Clean column names: strip BOM, whitespace, and special characters
                cleaned_columns = []
                for col in df.columns:
                    cleaned = str(col).strip().replace('\ufeff', '').replace('\u200b', '').replace('\ufffe', '')
                    cleaned_columns.append(cleaned)
                df.columns = cleaned_columns

                instagram_col = None
                for col in df.columns:
                    if 'instagram' in col.lower():
                        instagram_col = col
                        break

                if not instagram_col:
                    return Response('File must have an "instagram" column', status=400, mimetype='text/plain')

                usernames_series = df[instagram_col].dropna().astype(str)
                usernames_list = [u for u in (normalize_username(x) for x in usernames_series.tolist()) if u]
                target_usernames = ','.join(usernames_list)

            except Exception as e:
                return Response(f'Error parsing file: {str(e)}', status=400, mimetype='text/plain')
        else:
            data = request.json
            username = data.get('username')
            password = data.get('password')
            target_usernames = data.get('target_usernames')
            sheet_url = data.get('sheet_url')
            twofa_code = data.get('twofa_code')

            if not all([username, password]):
                return Response('Username and password are required', status=400, mimetype='text/plain')

            # Google Sheets mode
            if sheet_url:
                # Determine if this is a Google Drive file_id or a Google Sheets URL
                is_file_id = 'docs.google.com' not in sheet_url

                try:
                    if is_file_id:
                        # Google Drive file_id - use google_drive_client to read file
                        df = gdc.get_file_as_dataframe(sheet_url)

                        # Extract usernames
                        instagram_col = None
                        for col in df.columns:
                            if 'instagram' in col.lower():
                                instagram_col = col
                                break

                        if not instagram_col:
                            return Response(f'File must have an "instagram" column. Found columns: {list(df.columns)}', status=400, mimetype='text/plain')

                        usernames_series = df[instagram_col].dropna().astype(str)
                        usernames_list = [u for u in (normalize_username(x) for x in usernames_series.tolist()) if u]
                        target_usernames = ','.join(usernames_list)
                    else:
                        # Google Sheets URL - use existing function
                        usernames_list = read_usernames_from_sheet(sheet_url)
                        target_usernames = ','.join(usernames_list)
                except Exception as e:
                    return Response(f'Error reading from Google Sheet: {str(e)}', status=400, mimetype='text/plain')
            elif not target_usernames:
                return Response('Either target usernames or Google Sheets URL is required', status=400, mimetype='text/plain')

        result = check_message_status(username, password, target_usernames, twofa_code)
        if not result.get('success'):
            return Response(result.get('error', 'Unknown error'), status=500, mimetype='text/plain')

        # Build CSV
        results = result.get('results', [])
        df_out = pd.DataFrame(results, columns=['username', 'status', 'timestamp', 'reply_text'])
        csv_data = df_out.to_csv(index=False)

        filename = f"instagram_tracking_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        resp = Response(csv_data, mimetype='text/csv')
        resp.headers['Content-Disposition'] = f'attachment; filename="{filename}"'
        return resp
    except Exception as e:
        return Response(str(e), status=500, mimetype='text/plain')

@app.route('/start_outreach', methods=['POST'])
def start_outreach():
    global campaign_state

    try:
        print("[DEBUG] start_outreach called")

        # Check if campaign is already running
        if campaign_state['status'] in ['Running', 'Paused']:
            print("[DEBUG] Campaign already running")
            return jsonify({'success': False, 'error': 'Campaign already running'})

        # Get form data
        username = request.form.get('username')
        password = request.form.get('password')
        twofa_code = request.form.get('twofa_code')
        message = request.form.get('message')
        campaign_id = request.form.get('campaign_id')
        account_tier = request.form.get('account_tier', 'establecida')
        dm_per_hour = int(request.form.get('dm_per_hour', 40))
        dm_per_day = int(request.form.get('dm_per_day', 150))
        delay_min = int(request.form.get('delay_min', 90))
        delay_max = int(request.form.get('delay_max', 180))
        sheet_url = request.form.get('sheet_url')

        # Validate rate limits against account tier
        is_valid, validation_error = at.validate_rate_limits(
            account_tier, dm_per_hour, dm_per_day, delay_min, delay_max
        )
        if not is_valid:
            add_log(f"Rate limit warning for tier '{account_tier}': {validation_error}", "warning")
            # Don't block, just warn - user may have intentionally overridden

        # Load campaign if campaign_id provided
        campaign = None
        variable_mapping = None
        if campaign_id:
            campaign = cm.load_campaign(campaign_id)
            if not campaign:
                return jsonify({'success': False, 'error': f'Campaign {campaign_id} not found'})

        # Check if Google Sheets URL or file upload
        contacts_df = None  # Full contact data for campaigns
        usernames_list = None  # Just usernames for single message mode

        if sheet_url:
            # Determine if this is a Google Drive file_id or a Google Sheets URL
            is_file_id = 'docs.google.com' not in sheet_url

            try:
                if is_file_id:
                    # Google Drive file_id - use google_drive_client to read file
                    contacts_df = gdc.get_file_as_dataframe(sheet_url)

                    # Extract usernames for non-campaign mode
                    if not campaign:
                        instagram_col = None
                        for col in contacts_df.columns:
                            if 'instagram' in col.lower():
                                instagram_col = col
                                break

                        if not instagram_col:
                            return jsonify({'success': False, 'error': f'File must have an "instagram" column. Found columns: {list(contacts_df.columns)}'})

                        usernames_series = contacts_df[instagram_col].dropna().astype(str)
                        usernames_list = [u for u in (normalize_username(x) for x in usernames_series.tolist()) if u]
                else:
                    # Google Sheets URL - use existing functions
                    if campaign:
                        # Load full DataFrame for campaigns
                        contacts_df = read_contacts_from_sheet(sheet_url)
                    else:
                        # Just usernames for single message
                        usernames_list = read_usernames_from_sheet(sheet_url)
            except Exception as e:
                return jsonify({'success': False, 'error': f'Error reading from Google Sheet: {str(e)}'})
        elif 'file' in request.files and request.files['file'].filename:
            # Parse file
            file = request.files['file']
            filename = file.filename.lower()
            if filename.endswith('.csv'):
                # Try multiple encodings
                raw_data = file.stream.read()
                for encoding in ['utf-8', 'latin-1', 'cp1252', 'iso-8859-1']:
                    try:
                        df = pd.read_csv(io.StringIO(raw_data.decode(encoding)))
                        break
                    except (UnicodeDecodeError, UnicodeError):
                        continue
                else:
                    return jsonify({'success': False, 'error': 'Unable to decode CSV file. Please save as UTF-8.'})
            elif filename.endswith(('.xlsx', '.xls')):
                df = pd.read_excel(file.stream)
            else:
                return jsonify({'success': False, 'error': 'Unsupported file format'})

            # Find instagram column (case-insensitive)
            # Clean column names: strip BOM, whitespace, and special characters
            cleaned_columns = []
            for col in df.columns:
                cleaned = str(col).strip().replace('\ufeff', '').replace('\u200b', '').replace('\ufffe', '')
                cleaned_columns.append(cleaned)
            df.columns = cleaned_columns

            instagram_col = None
            for col in df.columns:
                if 'instagram' in col.lower():
                    instagram_col = col
                    break

            if not instagram_col:
                return jsonify({'success': False, 'error': f'File must have an "instagram" column. Found columns: {list(df.columns)}'})

            # Extract data based on mode
            if campaign:
                # Keep full DataFrame for campaigns
                contacts_df = df
            else:
                # Extract just usernames for single message mode
                usernames_series = df[instagram_col].dropna().astype(str)
                usernames_list = [u for u in (normalize_username(x) for x in usernames_series.tolist()) if u]
        else:
            return jsonify({'success': False, 'error': 'Either file upload or Google Sheets URL is required'})

        # Handle campaign mode
        if campaign:
            # Validate DataFrame has instagram column
            instagram_col = None
            for col in contacts_df.columns:
                if 'instagram' in col.lower():
                    instagram_col = col
                    break

            if not instagram_col:
                return jsonify({'success': False, 'error': f'File must have an "instagram" column. Found columns: {list(contacts_df.columns)}'})

            # Create auto variable mapping
            variables = campaign.get('variables', [])
            if variables:
                variable_mapping = vs.create_auto_mapping(variables, list(contacts_df.columns))

                # Validate mapping
                is_valid, missing = vs.validate_mapping(variables, list(contacts_df.columns), variable_mapping)
                if not is_valid:
                    return jsonify({
                        'success': False,
                        'error': f'Unable to automatically map variables: {", ".join(missing)}. Please ensure your file has columns matching these variable names.'
                    })

            # Extract usernames for campaign progress tracking
            usernames_series = contacts_df[instagram_col].dropna().astype(str)
            usernames_list = [u for u in (normalize_username(x) for x in usernames_series.tolist()) if u]

        # Validate we have contacts
        if not usernames_list:
            return jsonify({'success': False, 'error': 'No valid usernames found in file'})

        # Reset campaign state
        campaign_state['status'] = 'Starting'
        campaign_state['total'] = len(usernames_list)
        campaign_state['sent'] = 0
        campaign_state['success'] = 0
        campaign_state['failed'] = 0
        campaign_state['current_target'] = None
        campaign_state['logs'] = []
        campaign_state['stop_flag'] = False
        campaign_state['pause_flag'] = False
        campaign_state['campaign'] = campaign  # Store campaign data
        campaign_state['contacts_df'] = contacts_df  # Store full contact data
        campaign_state['variable_mapping'] = variable_mapping  # Store variable mapping
        campaign_state['sheet_url'] = sheet_url  # Store sheet URL for tracking updates
        campaign_state['account_tier'] = account_tier  # Store account tier for reference

        # Start campaign in background thread
        thread = threading.Thread(
            target=run_outreach_campaign,
            args=(username, password, usernames_list, message, dm_per_hour, dm_per_day, delay_min, delay_max, twofa_code, account_tier),
            daemon=True
        )
        campaign_state['thread'] = thread
        thread.start()

        print("[DEBUG] Campaign started successfully")
        return jsonify({'success': True})

    except Exception as e:
        print(f"[ERROR] start_outreach failed: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': str(e)})

@app.route('/outreach_status', methods=['GET'])
def outreach_status():
    global campaign_state

    # Get new logs since last poll
    logs = campaign_state['logs'].copy()
    campaign_state['logs'] = []  # Clear logs after sending

    return jsonify({
        'status': campaign_state['status'],
        'total': campaign_state['total'],
        'sent': campaign_state['sent'],
        'success': campaign_state['success'],
        'failed': campaign_state['failed'],
        'current_target': campaign_state['current_target'],
        'logs': logs
    })

@app.route('/pause_outreach', methods=['POST'])
def pause_outreach():
    global campaign_state
    campaign_state['pause_flag'] = True
    return jsonify({'success': True})

@app.route('/resume_outreach', methods=['POST'])
def resume_outreach():
    global campaign_state
    campaign_state['pause_flag'] = False
    return jsonify({'success': True})

@app.route('/stop_outreach', methods=['POST'])
def stop_outreach():
    global campaign_state
    campaign_state['stop_flag'] = True
    campaign_state['pause_flag'] = False
    return jsonify({'success': True})

# =============================================================================
# Campaign Management Routes
# =============================================================================

@app.route('/campaigns')
def campaigns():
    """Campaign list page"""
    return render_template('campaigns.html')

@app.route('/campaigns/editor')
def campaign_editor():
    """Campaign editor page (new or edit)"""
    campaign_id = request.args.get('id')
    return render_template('campaign_editor.html', campaign_id=campaign_id)

@app.route('/api/campaigns', methods=['GET'])
def get_campaigns():
    """Get all campaigns"""
    try:
        active_only = request.args.get('active_only', 'false').lower() == 'true'
        campaigns = cm.list_campaigns(active_only=active_only)
        return jsonify({'success': True, 'campaigns': campaigns})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/campaigns/<campaign_id>', methods=['GET'])
def get_campaign(campaign_id):
    """Get single campaign"""
    try:
        campaign = cm.load_campaign(campaign_id)
        if campaign:
            return jsonify({'success': True, 'campaign': campaign})
        else:
            return jsonify({'success': False, 'error': 'Campaign not found'}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/account_tiers', methods=['GET'])
def get_account_tiers():
    """Get all available account tiers with their rate limits"""
    try:
        tiers = {}
        for tier_id in at.get_all_tiers():
            tiers[tier_id] = at.get_tier_for_display(tier_id)
        return jsonify({'success': True, 'tiers': tiers})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/account_tiers/<tier_id>', methods=['GET'])
def get_account_tier(tier_id):
    """Get specific account tier details"""
    try:
        tier = at.get_tier_for_display(tier_id)
        if tier:
            tier['limits'] = at.get_tier_limits_for_api(tier_id)
            tier['defaults'] = at.get_tier_defaults(tier_id)
            return jsonify({'success': True, 'tier': tier})
        else:
            return jsonify({'success': False, 'error': 'Tier not found'}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# ==================== WARMUP SCHEDULE API ====================

@app.route('/api/warmup/start', methods=['POST'])
def start_warmup():
    """Start a warmup schedule for an account"""
    try:
        data = request.json
        username = data.get('username') or os.getenv('INSTAGRAM_USERNAME')
        account_tier = data.get('account_tier', 'nueva')
        
        if not username:
            return jsonify({'success': False, 'error': 'Username required'}), 400
        
        progress = ws.start_warmup(username, account_tier)
        
        return jsonify({
            'success': True,
            'warmup': {
                'username': progress.username,
                'account_tier': progress.account_tier,
                'total_days': progress.total_days,
                'start_date': progress.warmup_start_date,
                'end_date': progress.warmup_end_date,
                'current_limits': {
                    'dm_per_hour': progress.current_dm_per_hour,
                    'dm_per_day': progress.current_dm_per_day,
                    'delay_min': progress.current_delay_min,
                    'delay_max': progress.current_delay_max
                }
            }
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/warmup/status/<username>', methods=['GET'])
def get_warmup_status(username):
    """Get warmup status for an account"""
    try:
        display = ws.get_warmup_schedule_display(username)
        return jsonify({'success': True, 'warmup': display})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/warmup/active', methods=['GET'])
def get_active_warmups():
    """Get all active warmup schedules"""
    try:
        active = ws.list_active_warmups()
        warmups = []
        for w in active:
            warmups.append({
                'username': w.username,
                'account_tier': w.account_tier,
                'current_day': w.current_day,
                'total_days': w.total_days,
                'current_dm_per_hour': w.current_dm_per_hour,
                'current_dm_per_day': w.current_dm_per_day
            })
        return jsonify({'success': True, 'warmups': warmups})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/warmup/cancel/<username>', methods=['POST'])
def cancel_warmup(username):
    """Cancel a warmup schedule"""
    try:
        cancelled = ws.cancel_warmup(username)
        if cancelled:
            return jsonify({'success': True, 'message': f'Warmup cancelled for {username}'})
        else:
            return jsonify({'success': False, 'error': 'No active warmup found'}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/warmup/complete/<username>', methods=['POST'])
def complete_warmup(username):
    """Mark warmup as completed early"""
    try:
        completed = ws.complete_warmup_early(username)
        if completed:
            return jsonify({'success': True, 'message': f'Warmup completed for {username}'})
        else:
            return jsonify({'success': False, 'error': 'No active warmup found'}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# ==================== ACCOUNT POOL API ====================

@app.route('/api/pool/status', methods=['GET'])
def get_pool_status():
    """Get complete account pool status"""
    try:
        status = ap.get_pool_status()
        capacity = ap.get_pool_capacity()
        status['capacity'] = capacity
        return jsonify({'success': True, 'pool': status})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/pool/accounts', methods=['GET'])
def list_pool_accounts():
    """List all accounts in the pool"""
    try:
        accounts = ap.list_accounts()
        return jsonify({'success': True, 'accounts': accounts})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/pool/add', methods=['POST'])
def add_pool_account():
    """Add an account to the rotation pool"""
    try:
        data = request.json
        username = data.get('username')
        password = data.get('password')
        account_tier = data.get('account_tier', 'nueva')
        notes = data.get('notes', '')

        if not username or not password:
            return jsonify({'success': False, 'error': 'Username and password required'}), 400

        tier = at.get_tier(account_tier)
        if not tier:
            return jsonify({'success': False, 'error': f'Invalid tier: {account_tier}'}), 400

        success = ap.add_account(username, password, account_tier, notes)
        if success:
            return jsonify({'success': True, 'message': f'Account {username} added to pool'})
        else:
            return jsonify({'success': False, 'error': f'Account {username} already exists in pool'}), 409
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/pool/remove/<username>', methods=['DELETE'])
def remove_pool_account(username):
    """Remove an account from the pool"""
    try:
        success = ap.remove_account(username)
        if success:
            return jsonify({'success': True, 'message': f'Account {username} removed'})
        else:
            return jsonify({'success': False, 'error': 'Account not found'}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/pool/enable/<username>', methods=['POST'])
def enable_pool_account(username):
    """Enable an account in the pool"""
    try:
        success = ap.enable_account(username)
        if success:
            return jsonify({'success': True, 'message': f'Account {username} enabled'})
        else:
            return jsonify({'success': False, 'error': 'Account not found'}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/pool/disable/<username>', methods=['POST'])
def disable_pool_account(username):
    """Disable an account (skipped during rotation)"""
    try:
        success = ap.disable_account(username)
        if success:
            return jsonify({'success': True, 'message': f'Account {username} disabled'})
        else:
            return jsonify({'success': False, 'error': 'Account not found'}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/pool/cooldown/<username>', methods=['POST'])
def set_pool_cooldown(username):
    """Put an account in cooldown"""
    try:
        data = request.json or {}
        hours = data.get('hours', 1.0)
        reason = data.get('reason', 'Manual cooldown')

        ap.set_cooldown(username, hours=hours, reason=reason)
        return jsonify({'success': True, 'message': f'Account {username} in cooldown for {hours}h'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/pool/next', methods=['GET'])
def get_next_pool_account():
    """Get the next available account for sending"""
    try:
        account = ap.get_next_available_account()
        if account:
            # Don't expose password in response
            safe_account = {
                'username': account['username'],
                'account_tier': account['account_tier'],
                'dm_sent_today': account['dm_sent_today'],
                'dm_sent_this_hour': account['dm_sent_this_hour']
            }
            return jsonify({'success': True, 'account': safe_account})
        else:
            return jsonify({'success': False, 'error': 'No accounts available (all at limit or in cooldown)'}), 503
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/pool/capacity', methods=['GET'])
def get_pool_capacity():
    """Get remaining sending capacity across all accounts"""
    try:
        capacity = ap.get_pool_capacity()
        return jsonify({'success': True, 'capacity': capacity})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# ==================== SEQUENCES API ====================

@app.route('/api/sequences', methods=['GET'])
def list_sequences():
    """List all sequences"""
    try:
        active_only = request.args.get('active_only', 'false').lower() == 'true'
        sequences = sm.list_sequences(active_only=active_only)
        return jsonify({'success': True, 'sequences': sequences})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/sequences', methods=['POST'])
def create_sequence():
    """Create a new follow-up sequence"""
    try:
        data = request.json
        name = data.get('name')
        steps = data.get('steps', [])
        description = data.get('description', '')
        url_after_step = data.get('url_after_step', 2)
        default_url = data.get('default_url', '')
        shorten_urls = data.get('shorten_urls', True)

        if not name:
            return jsonify({'success': False, 'error': 'Sequence name is required'}), 400
        if not steps:
            return jsonify({'success': False, 'error': 'At least 1 step is required'}), 400

        seq = sm.create_sequence(
            name=name,
            steps=steps,
            description=description,
            url_after_step=url_after_step,
            default_url=default_url,
            shorten_urls=shorten_urls
        )
        return jsonify({'success': True, 'sequence': seq})
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/sequences/<sequence_id>', methods=['GET'])
def get_sequence(sequence_id):
    """Get a specific sequence"""
    try:
        seq = sm.load_sequence(sequence_id)
        if seq:
            return jsonify({'success': True, 'sequence': seq})
        return jsonify({'success': False, 'error': 'Sequence not found'}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/sequences/<sequence_id>', methods=['PUT'])
def update_sequence(sequence_id):
    """Update a sequence"""
    try:
        data = request.json
        seq = sm.update_sequence(sequence_id, data)
        return jsonify({'success': True, 'sequence': seq})
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/sequences/<sequence_id>', methods=['DELETE'])
def delete_sequence(sequence_id):
    """Delete a sequence"""
    try:
        deleted = sm.delete_sequence(sequence_id)
        if deleted:
            return jsonify({'success': True, 'message': 'Sequence deleted'})
        return jsonify({'success': False, 'error': 'Sequence not found'}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/sequences/templates', methods=['GET'])
def get_sequence_templates():
    """Get pre-built sequence templates"""
    try:
        templates = sm.get_sequence_templates()
        return jsonify({'success': True, 'templates': templates})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/sequences/<sequence_id>/enroll', methods=['POST'])
def enroll_in_sequence(sequence_id):
    """Enroll a contact in a sequence"""
    try:
        data = request.json
        username = data.get('username')
        contact_data = data.get('contact_data', {})

        if not username:
            return jsonify({'success': False, 'error': 'Username required'}), 400

        enrolled = sm.enroll_contact(sequence_id, username, contact_data)
        if enrolled:
            return jsonify({'success': True, 'message': f'{username} enrolled in sequence'})
        return jsonify({'success': False, 'error': 'Contact already enrolled'}), 409
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/sequences/<sequence_id>/progress', methods=['GET'])
def get_sequence_progress(sequence_id):
    """Get sequence execution progress"""
    try:
        progress = sm.get_sequence_progress(sequence_id)
        return jsonify({'success': True, 'progress': progress})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/sequences/<sequence_id>/pending', methods=['GET'])
def get_sequence_pending(sequence_id):
    """Get pending messages for a sequence"""
    try:
        pending = sm.get_pending_messages(sequence_id)
        return jsonify({'success': True, 'pending': pending, 'count': len(pending)})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/sequences/<sequence_id>/contact/<username>/replied', methods=['POST'])
def mark_contact_replied(sequence_id, username):
    """Mark a contact as having replied (stops the sequence)"""
    try:
        sm.mark_contact_replied(sequence_id, username)
        return jsonify({'success': True, 'message': f'Sequence stopped for {username} (replied)'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/sequences/<sequence_id>/contact/<username>/stop', methods=['POST'])
def stop_contact_in_sequence(sequence_id, username):
    """Stop a sequence for a specific contact"""
    try:
        data = request.json or {}
        reason = data.get('reason', 'manual')
        sm.stop_contact_sequence(sequence_id, username, reason)
        return jsonify({'success': True, 'message': f'Sequence stopped for {username}'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# ==================== LINK SHORTENER API ====================

@app.route('/api/links/shorten', methods=['POST'])
def shorten_link():
    """Shorten a URL"""
    try:
        data = request.json
        url = data.get('url')
        service = data.get('service')  # Optional override
        campaign_name = data.get('campaign_name', '')
        add_tracking = data.get('add_tracking', True)

        if not url:
            return jsonify({'success': False, 'error': 'URL is required'}), 400

        if not ls.is_valid_url(url):
            return jsonify({'success': False, 'error': 'Invalid URL format'}), 400

        # Add tracking if requested
        if add_tracking and campaign_name:
            url = ls.add_utm_params(url, campaign=campaign_name)

        # Shorten
        short_url = ls.shorten_url(url, service=service)

        return jsonify({
            'success': True,
            'original_url': data.get('url'),
            'shortened_url': short_url,
            'service': service or ls.SHORTENER_SERVICE
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/links/config', methods=['GET'])
def get_link_config():
    """Get link shortener configuration"""
    try:
        config = ls.get_shortener_config()
        return jsonify({'success': True, 'config': config})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/links/preview', methods=['POST'])
def preview_link():
    """Preview what a link will look like with tracking + shortening"""
    try:
        data = request.json
        url = data.get('url', '')
        campaign_name = data.get('campaign_name', '')
        contact_username = data.get('contact_username', 'example_user')
        shorten = data.get('shorten', True)

        if not url:
            return jsonify({'success': False, 'error': 'URL is required'}), 400

        final = ls.prepare_link_for_message(
            url,
            campaign_name=campaign_name,
            contact_username=contact_username,
            shorten=shorten,
            add_tracking=True
        )

        return jsonify({
            'success': True,
            'original': url,
            'final': final,
            'shortened': shorten
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# ==================== PERSONALIZATION API ====================

@app.route('/api/personalization/variables', methods=['GET'])
def get_available_variables():
    """Get all available built-in variables"""
    try:
        variables = vs.get_available_variables_info()
        return jsonify({'success': True, 'variables': variables})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/personalization/score', methods=['POST'])
def get_message_score():
    """Calculate anti-spam uniqueness score for a message"""
    try:
        data = request.json
        message = data.get('message', '')

        if not message:
            return jsonify({'success': False, 'error': 'Message is required'}), 400

        score = vs.get_message_uniqueness_score(message)
        return jsonify({'success': True, 'score': score})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/personalization/preview', methods=['POST'])
def preview_personalization():
    """Preview personalized message with sample data"""
    try:
        data = request.json
        message = data.get('message', '')
        contact_data = data.get('contact_data', {'name': 'Juan', 'company': 'TechCo'})
        link_url = data.get('link_url')

        if not message:
            return jsonify({'success': False, 'error': 'Message is required'}), 400

        # Generate 3 variations to show spin syntax effect
        variations = []
        variables = vs.detect_variables(message)
        mapping = {v: v for v in variables if v in contact_data}

        for i in range(3):
            personalized = vs.personalize_message(
                message, contact_data, mapping, link_url=link_url
            )
            variations.append(personalized)

        return jsonify({
            'success': True,
            'variations': variations,
            'variables_detected': variables,
            'spin_groups': vs.detect_spin_groups(message)
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/campaigns', methods=['POST'])
def create_campaign():
    """Create new campaign"""
    try:
        data = request.json

        # Extract required fields
        name = data.get('campaign_name')
        messages = data.get('messages', [])
        description = data.get('description', '')
        rate_limits = data.get('rate_limits')

        # Create campaign
        campaign = cm.create_campaign(
            name=name,
            messages=messages,
            description=description,
            rate_limits=rate_limits
        )

        return jsonify({'success': True, 'campaign': campaign})
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/campaigns/<campaign_id>', methods=['PUT'])
def update_campaign(campaign_id):
    """Update existing campaign"""
    try:
        data = request.json
        campaign = cm.update_campaign(campaign_id, data)
        return jsonify({'success': True, 'campaign': campaign})
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/campaigns/<campaign_id>', methods=['DELETE'])
def delete_campaign(campaign_id):
    """Delete campaign"""
    try:
        deleted = cm.delete_campaign(campaign_id)
        if deleted:
            return jsonify({'success': True})
        else:
            return jsonify({'success': False, 'error': 'Campaign not found'}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/campaigns/<campaign_id>/duplicate', methods=['POST'])
def duplicate_campaign(campaign_id):
    """Duplicate campaign"""
    try:
        data = request.json or {}
        new_name = data.get('new_name')
        campaign = cm.duplicate_campaign(campaign_id, new_name)
        return jsonify({'success': True, 'campaign': campaign})
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# =============================================================================
# Google Drive Integration Routes
# =============================================================================

@app.route('/api/gdrive/folders', methods=['GET'])
def get_gdrive_folders():
    """Get folders from Google Drive"""
    try:
        parent_id = request.args.get('parent_id')
        folders = gdc.list_folders(parent_folder_id=parent_id)
        return jsonify({'success': True, 'folders': folders})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/gdrive/files', methods=['GET'])
def get_gdrive_files():
    """Get files from Google Drive folder"""
    try:
        folder_id = request.args.get('folder_id')
        files = gdc.list_files(folder_id=folder_id)
        return jsonify({'success': True, 'files': files})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/gdrive/file/<file_id>', methods=['GET'])
def get_gdrive_file(file_id):
    """Get file metadata from Google Drive"""
    try:
        metadata = gdc.get_file_metadata(file_id)
        return jsonify({'success': True, 'file': metadata})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/gdrive/file/<file_id>/url', methods=['GET'])
def get_gdrive_file_url(file_id):
    """Get Google Sheets URL from file ID"""
    try:
        url = gdc.get_sheet_url_from_file_id(file_id)
        return jsonify({'success': True, 'url': url})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/gdrive/search', methods=['GET'])
def search_gdrive():
    """Search Google Drive files"""
    try:
        query = request.args.get('q', '')
        folder_id = request.args.get('folder_id')
        files = gdc.search_files(query, folder_id=folder_id)
        return jsonify({'success': True, 'files': files})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

if __name__ == '__main__':
    import os
    port = int(os.environ.get('PORT', 8000))
    debug = os.environ.get('DEBUG', 'False') == 'True'
    app.run(host='0.0.0.0', port=port, debug=debug, threaded=True)

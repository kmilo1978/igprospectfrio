#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Link Shortener - URL shortening with tracking parameters

Supports:
- TinyURL (free, no API key needed)
- Bitly (requires API key for custom domains)
- Custom domain redirect (self-hosted)
- UTM parameter injection for tracking
- Per-contact unique links for response tracking
"""

import os
import re
import json
import hashlib
import requests
from typing import Optional, Dict, List
from urllib.parse import urlencode, urlparse, urlunparse, parse_qs, urljoin


# Config
BITLY_API_KEY = os.getenv('BITLY_API_KEY', '')
SHORTENER_SERVICE = os.getenv('SHORTENER_SERVICE', 'tinyurl')  # tinyurl, bitly, custom
CUSTOM_SHORT_DOMAIN = os.getenv('CUSTOM_SHORT_DOMAIN', '')  # e.g., https://yourdomain.com/r/

# Cache to avoid re-shortening same URLs
LINK_CACHE_FILE = "link_cache.json"


def _load_cache() -> Dict:
    """Load shortened link cache"""
    if not os.path.exists(LINK_CACHE_FILE):
        return {}
    try:
        with open(LINK_CACHE_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def _save_cache(cache: Dict):
    """Save shortened link cache"""
    try:
        with open(LINK_CACHE_FILE, 'w', encoding='utf-8') as f:
            json.dump(cache, f, indent=2)
    except Exception:
        pass


# ==================== SHORTENER SERVICES ====================

def shorten_tinyurl(url: str) -> Optional[str]:
    """
    Shorten URL using TinyURL (free, no API key)
    
    Args:
        url: Original URL to shorten
    
    Returns:
        Shortened URL or None on failure
    """
    try:
        api_url = f"https://tinyurl.com/api-create.php?url={url}"
        response = requests.get(api_url, timeout=10)
        if response.status_code == 200:
            short_url = response.text.strip()
            if short_url.startswith('http'):
                return short_url
    except Exception as e:
        print(f"[!] TinyURL error: {e}")
    return None


def shorten_bitly(url: str, custom_alias: str = None) -> Optional[str]:
    """
    Shorten URL using Bitly API
    
    Args:
        url: Original URL to shorten
        custom_alias: Optional custom back-half (e.g., "mi-link")
    
    Returns:
        Shortened URL or None on failure
    """
    if not BITLY_API_KEY:
        print("[!] BITLY_API_KEY not set. Add to .env file.")
        return None

    try:
        headers = {
            'Authorization': f'Bearer {BITLY_API_KEY}',
            'Content-Type': 'application/json'
        }
        payload = {
            'long_url': url,
            'domain': 'bit.ly'
        }
        if custom_alias:
            payload['custom_bitlinks'] = [f'bit.ly/{custom_alias}']

        response = requests.post(
            'https://api-ssl.bitly.com/v4/shorten',
            json=payload,
            headers=headers,
            timeout=10
        )

        if response.status_code in [200, 201]:
            data = response.json()
            return data.get('link')
        else:
            print(f"[!] Bitly error: {response.status_code} - {response.text}")
    except Exception as e:
        print(f"[!] Bitly error: {e}")
    return None


def generate_custom_short(url: str, identifier: str = None) -> str:
    """
    Generate a custom short link using your own domain
    
    Requires: CUSTOM_SHORT_DOMAIN set in .env
    The redirect logic must be handled by your own server
    
    Args:
        url: Original URL
        identifier: Custom identifier or auto-generated hash
    
    Returns:
        Custom short URL
    """
    if not CUSTOM_SHORT_DOMAIN:
        return url

    if not identifier:
        # Generate short hash from URL
        identifier = hashlib.md5(url.encode()).hexdigest()[:8]

    base = CUSTOM_SHORT_DOMAIN.rstrip('/')
    return f"{base}/{identifier}"


# ==================== UTM PARAMETERS ====================

def add_utm_params(url: str, source: str = "instagram", medium: str = "dm",
                   campaign: str = "", content: str = "", term: str = "") -> str:
    """
    Add UTM tracking parameters to a URL
    
    Args:
        url: Base URL
        source: utm_source (default: instagram)
        medium: utm_medium (default: dm)
        campaign: utm_campaign (e.g., campaign name)
        content: utm_content (e.g., message variant)
        term: utm_term (e.g., target segment)
    
    Returns:
        URL with UTM parameters appended
    """
    parsed = urlparse(url)
    existing_params = parse_qs(parsed.query)

    utm_params = {}
    if source:
        utm_params['utm_source'] = source
    if medium:
        utm_params['utm_medium'] = medium
    if campaign:
        utm_params['utm_campaign'] = campaign
    if content:
        utm_params['utm_content'] = content
    if term:
        utm_params['utm_term'] = term

    # Merge with existing params
    existing_params.update(utm_params)

    # Rebuild URL
    query_string = urlencode(existing_params, doseq=True)
    new_url = urlunparse((
        parsed.scheme, parsed.netloc, parsed.path,
        parsed.params, query_string, parsed.fragment
    ))

    return new_url


def create_tracked_link(url: str, campaign_name: str = "", 
                        contact_username: str = "") -> str:
    """
    Create a fully tracked link with UTM params
    
    Args:
        url: Base URL
        campaign_name: Campaign identifier
        contact_username: Target contact for tracking
    
    Returns:
        URL with tracking parameters
    """
    return add_utm_params(
        url,
        source="instagram",
        medium="dm",
        campaign=campaign_name,
        content=contact_username
    )


# ==================== MAIN SHORTENER ====================

def shorten_url(url: str, service: str = None, use_cache: bool = True) -> Optional[str]:
    """
    Shorten a URL using the configured service
    
    Args:
        url: URL to shorten
        service: Override service (tinyurl, bitly, custom)
        use_cache: Whether to use cached results
    
    Returns:
        Shortened URL or original URL on failure
    """
    if not url or not url.startswith('http'):
        return url

    service = service or SHORTENER_SERVICE

    # Check cache
    if use_cache:
        cache = _load_cache()
        cache_key = f"{service}:{url}"
        if cache_key in cache:
            return cache[cache_key]

    # Shorten
    short_url = None
    
    if service == 'tinyurl':
        short_url = shorten_tinyurl(url)
    elif service == 'bitly':
        short_url = shorten_bitly(url)
    elif service == 'custom':
        short_url = generate_custom_short(url)
    else:
        short_url = shorten_tinyurl(url)  # Default fallback

    # Cache result
    if short_url and use_cache:
        cache = _load_cache()
        cache_key = f"{service}:{url}"
        cache[cache_key] = short_url
        _save_cache(cache)

    return short_url or url


def prepare_link_for_message(url: str, campaign_name: str = "",
                             contact_username: str = "",
                             shorten: bool = True,
                             add_tracking: bool = True) -> str:
    """
    Full link preparation pipeline:
    1. Add UTM tracking params
    2. Shorten the URL
    
    Args:
        url: Original URL
        campaign_name: Campaign name for tracking
        contact_username: Contact for per-user tracking
        shorten: Whether to shorten
        add_tracking: Whether to add UTM params
    
    Returns:
        Final ready-to-send URL
    """
    final_url = url

    # Step 1: Add tracking
    if add_tracking:
        final_url = create_tracked_link(final_url, campaign_name, contact_username)

    # Step 2: Shorten
    if shorten:
        final_url = shorten_url(final_url)

    return final_url


# ==================== VALIDATION ====================

def is_valid_url(url: str) -> bool:
    """Check if string is a valid URL"""
    pattern = re.compile(
        r'^https?://'
        r'(?:(?:[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?\.)+[A-Z]{2,6}\.?|'
        r'localhost|'
        r'\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})'
        r'(?::\d+)?'
        r'(?:/?|[/?]\S+)$', re.IGNORECASE
    )
    return bool(pattern.match(url))


def extract_urls_from_message(message: str) -> List[str]:
    """Extract all URLs from a message"""
    pattern = r'https?://[^\s<>"{}|\\^`\[\]]+'
    return re.findall(pattern, message)


# ==================== CONFIGURATION ====================

def get_shortener_config() -> Dict:
    """Get current shortener configuration"""
    return {
        'service': SHORTENER_SERVICE,
        'bitly_configured': bool(BITLY_API_KEY),
        'custom_domain': CUSTOM_SHORT_DOMAIN or None,
        'available_services': ['tinyurl', 'bitly', 'custom'],
        'cache_file': LINK_CACHE_FILE,
        'cache_size': len(_load_cache())
    }


def clear_cache():
    """Clear the link cache"""
    _save_cache({})
    print("[*] Link cache cleared")


if __name__ == "__main__":
    print("Link Shortener Demo")
    print("=" * 60)
    
    # Demo URL
    test_url = "https://example.com/landing-page"
    
    # Add tracking
    tracked = create_tracked_link(test_url, "summer_campaign", "juan_perez")
    print(f"\nOriginal: {test_url}")
    print(f"With UTM: {tracked}")
    
    # Shorten (using TinyURL)
    print(f"\nShortening with TinyURL...")
    short = shorten_url(tracked)
    print(f"Shortened: {short}")
    
    # Full pipeline
    print(f"\nFull pipeline:")
    final = prepare_link_for_message(
        "https://example.com/offer",
        campaign_name="cold_outreach",
        contact_username="maria_lopez",
        shorten=True,
        add_tracking=True
    )
    print(f"Final link: {final}")
    
    # Config
    print(f"\nConfig: {get_shortener_config()}")

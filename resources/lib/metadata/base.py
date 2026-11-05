"""
BDIX metadata.base — base HTTP client with rate limiting, 429 backoff, and
response caching.

TMDB's API Terms of Use allow caching responses for up to 6 months, and TVDB
recommends a local DB copy / caching proxy.  BDIX keeps an in-memory response
cache keyed by (url, params) so repeated scrapes of the same title/year don't
re-hit the network.
"""

import json
import time
import xbmc

from resources.lib.core.http import HttpClient
from resources.lib.core.telemetry import log

# Approximate seconds per month (30 days)
_CONFIG_CACHE_SECONDS = 30 * 24 * 3600

# Default TTL for metadata responses (24 hours)
_RESPONSE_CACHE_SECONDS = 24 * 3600

# Rate limiting: ~4 req/sec, well under TMDb's 40/10s limit and TVDB limits
_MIN_REQUEST_DELAY = 0.25


class _BaseClient:
    """Base HTTP client with rate limiting, 429 backoff, and response caching."""

    def __init__(self, base_url, api_key, language="en", search_language=""):
        self.base_url = base_url
        self.api_key = api_key
        self.language = language
        self.search_language = search_language or language
        self.http = HttpClient(
            delay=_MIN_REQUEST_DELAY,
            user_agent="Mozilla/5.0 (X11; Linux x86_64) Kodi/21.0 Omega BDIX Add-on",
        )
        self._last_request = 0.0
        self._min_delay = _MIN_REQUEST_DELAY
        # Response cache: key -> (expiry_ts, parsed_json)
        self._response_cache = {}

    def _get(self, url, params=None, headers=None, cache_ttl=_RESPONSE_CACHE_SECONDS):
        # Build a cache key from the url and params (ignore headers for keying).
        key = (url, tuple(sorted((params or {}).items())))
        now = time.time()
        cached = self._response_cache.get(key)
        if cached is not None:
            expiry, value = cached
            if now < expiry:
                return value

        ok, body, error = self.http.get(url, params=params, headers=headers, timeout=15)
        if not ok:
            log(
                f"BDIX metadata: API error fetching {url}: {error}",
                xbmc.LOGERROR,
            )
            return None
        try:
            value = json.loads(body)
        except (ValueError, TypeError) as exc:
            log(
                f"BDIX metadata: JSON decode failed for {url}: {exc}",
                xbmc.LOGERROR,
            )
            return None

        # Store successful lookups in the response cache.
        self._response_cache[key] = (now + cache_ttl, value)
        return value

    def clear_response_cache(self):
        """Drop all cached metadata responses (call when the user clears cache)."""
        self._response_cache.clear()

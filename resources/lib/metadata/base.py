"""
BDIX metadata.base — base HTTP client with rate limiting and error logging.

Extracted from resources/lib/metadata.py as part of the file/folder
reorganisation. No logic changes — pure structural split.
"""

import json
import xbmc

from resources.lib.core.http import HttpClient
from resources.lib.core.telemetry import log

# Approximate seconds per month (30 days)
_CONFIG_CACHE_SECONDS = 30 * 24 * 3600

# Rate limiting: ~4 req/sec, well under TMDb's 40/10s limit and TVDB limits
_MIN_REQUEST_DELAY = 0.25


class _BaseClient:
    """Base HTTP client with rate limiting and error logging."""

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

    def _get(self, url, params=None, headers=None):
        ok, body, error = self.http.get(url, params=params, headers=headers, timeout=15)
        if not ok:
            log(
                f"BDIX metadata: API error fetching {url}: {error}",
                xbmc.LOGERROR,
            )
            return None
        try:
            return json.loads(body)
        except (ValueError, TypeError) as exc:
            log(
                f"BDIX metadata: JSON decode failed for {url}: {exc}",
                xbmc.LOGERROR,
            )
            return None

"""
Shared HTTP client for the BDIX addon.

Uses ``requests`` (script.module.requests in Kodi) so the HTTP implementation
lives in a single place.  All callers go through this class.

``get(url)`` returns ``(ok: bool, body: str, error: str | None)``.
``head(url)`` returns ``(ok: bool, status: int, error: str | None)``.
``post(url, json=...)`` returns ``(ok: bool, body: str, error: str | None)``.
"""

import time

try:
    import requests
except ImportError:  # pragma: no cover - Kodi provides script.module.requests
    requests = None

try:
    import xbmc
except ImportError:
    xbmc = None

from resources.lib.core.settings import is_connection_notifications_enabled
from resources.lib.core.telemetry import log, log_and_notify

_MAX_RETRIES = 3
_BACKOFF_BASE = 1.0  # seconds, doubled on each retry


class HttpClient:
    """Thin requests wrapper with optional rate-limiting and 429 backoff."""

    def __init__(self, delay: float = 0.0, user_agent: str | None = None, addon=None):
        self.delay = delay
        self._last_request = 0.0
        self.addon = addon
        self._default_headers = {
            "User-Agent": user_agent
            or "Mozilla/5.0 (X11; Linux x86_64) Kodi/21.0 Omega BDIX Add-on",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
        }
        self._session = None
        if requests is not None:
            self._session = requests.Session()
            self._session.headers.update(self._default_headers)

    def _rate_limit(self):
        if self.delay > 0:
            elapsed = time.time() - self._last_request
            if elapsed < self.delay:
                time.sleep(self.delay - elapsed)

    def _merge_headers(self, headers):
        merged = dict(self._default_headers)
        merged.update(headers or {})
        return merged

    def _encode_params(self, url, params):
        return url

    def get(self, url, timeout=None, headers=None, params=None):
        if params:
            import urllib.parse

            query = urllib.parse.urlencode(params)
            separator = "&" if "?" in url else "?"
            url = url + separator + query

        if xbmc is not None:
            log(f"BDIX HTTP: GET {url}", xbmc.LOGDEBUG)
        if self._session is None:
            return False, "", "requests not available"

        backoff = _BACKOFF_BASE
        last_body = ""
        last_status = None
        for attempt in range(_MAX_RETRIES + 1):
            self._rate_limit()
            self._last_request = time.time()
            try:
                resp = self._session.get(
                    url, headers=headers or {}, params=None, timeout=timeout or 15
                )
                last_body = resp.text
                last_status = resp.status_code
                if xbmc is not None:
                    log(
                        f"BDIX HTTP: GET {url} -> {len(last_body)} bytes (attempt {attempt + 1})",
                        xbmc.LOGDEBUG,
                    )
                if resp.status_code == 429 and attempt < _MAX_RETRIES:
                    retry_after = resp.headers.get("Retry-After")
                    if retry_after:
                        try:
                            wait = float(retry_after)
                        except (ValueError, TypeError):
                            wait = backoff
                    else:
                        wait = backoff
                    log(
                        f"BDIX HTTP: rate limited on {url}, retrying in {wait}s",
                        xbmc.LOGWARNING,
                    )
                    time.sleep(wait)
                    backoff *= 2
                    continue
                if resp.status_code >= 400:
                    return False, last_body, f"HTTP {resp.status_code}"
                return True, last_body, None
            except (requests.RequestException, ConnectionError, OSError) as exc:
                if xbmc is not None:
                    log_and_notify(
                        "Connection failed while fetching data.",
                        technical_details="BDIX HTTP: GET {} FAILED: {}".format(url, exc),
                        level=xbmc.LOGWARNING,
                        addon=self.addon,
                        notify=is_connection_notifications_enabled(self.addon),
                    )
                return False, "", str(exc)
        return False, last_body, f"HTTP {last_status} (retries exhausted)"

    def head(self, url, timeout=None, headers=None):
        self._rate_limit()
        self._last_request = time.time()
        if xbmc is not None:
            log(f"BDIX HTTP: HEAD {url}", xbmc.LOGDEBUG)
        if self._session is None:
            return False, 0, "requests not available"
        try:
            resp = self._session.head(url, headers=headers or {}, timeout=timeout or 10)
            if xbmc is not None:
                log(f"BDIX HTTP: HEAD {url} -> {resp.status_code}", xbmc.LOGDEBUG)
            return True, resp.status_code, None
        except (requests.RequestException, ConnectionError, OSError) as exc:
            if xbmc is not None:
                log_and_notify(
                    "Connection failed while checking resource.",
                    technical_details="BDIX HTTP: HEAD {} FAILED: {}".format(url, exc),
                    level=xbmc.LOGWARNING,
                    addon=self.addon,
                    notify=is_connection_notifications_enabled(self.addon),
                )
            return False, 0, str(exc)

    def post(self, url, timeout=None, headers=None, json_data=None):
        self._rate_limit()
        self._last_request = time.time()
        if xbmc is not None:
            log(f"BDIX HTTP: POST {url}", xbmc.LOGDEBUG)
        if self._session is None:
            return False, "", "requests not available"
        try:
            resp = self._session.post(
                url,
                headers=headers or {},
                json=json_data,
                timeout=timeout or 15,
            )
            body = resp.text
            if xbmc is not None:
                log(f"BDIX HTTP: POST {url} -> {len(body)} bytes", xbmc.LOGDEBUG)
            if resp.status_code >= 400:
                return False, body, f"HTTP {resp.status_code}"
            return True, body, None
        except (requests.RequestException, ConnectionError, OSError) as exc:
            if xbmc is not None:
                log_and_notify(
                    "Connection failed while sending data.",
                    technical_details="BDIX HTTP: POST {} FAILED: {}".format(url, exc),
                    level=xbmc.LOGWARNING,
                    addon=self.addon,
                    notify=is_connection_notifications_enabled(self.addon),
                )
            return False, "", str(exc)

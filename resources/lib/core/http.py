"""
Shared HTTP client for the BDIX addon.

Uses Python's stdlib ``urllib.request`` so no vendored third-party stack is
needed.  All callers (addon, service, doctor, metadata) go through this one
class so the HTTP implementation lives in a single place.

``get(url)`` returns ``(ok: bool, body: str, error: str | None)``.
``head(url)`` returns ``(ok: bool, status: int, error: str | None)``.
``post(url, json=...)`` returns ``(ok: bool, body: str, error: str | None)``.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

try:
    import xbmc
except ImportError:
    xbmc = None


class HttpClient:
    """Thin urllib.request wrapper with optional rate-limiting.

    Args:
        delay: Minimum seconds between requests (0 = no delay).
        user_agent: User-Agent header value.
    """

    def __init__(self, delay: float = 0.0, user_agent: str | None = None):
        self.delay = delay
        self._last_request = 0.0
        self._default_headers = {
            "User-Agent": user_agent
            or "Mozilla/5.0 (X11; Linux x86_64) Kodi/21.0 Omega BDIX Add-on",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
        }

    def _rate_limit(self):
        if self.delay > 0:
            elapsed = time.time() - self._last_request
            if elapsed < self.delay:
                time.sleep(self.delay - elapsed)

    def _build_request(self, url, headers, method="GET", data=None):
        merged = dict(self._default_headers)
        merged.update(headers or {})
        if data is not None and "Content-Type" not in {k.lower() for k in merged}:
            merged["Content-Type"] = "application/json"
        return urllib.request.Request(url, data=data, headers=merged, method=method)

    def _encode_params(self, url, params):
        if not params:
            return url
        query = urllib.parse.urlencode(params)
        separator = "&" if "?" in url else "?"
        return url + separator + query

    def get(self, url, timeout=None, headers=None, params=None):
        """Perform a GET request.

        Returns:
            (ok, body, error) where body is the decoded response text.
        """
        self._rate_limit()
        self._last_request = time.time()
        url = self._encode_params(url, params)
        if xbmc is not None:
            xbmc.log(f"BDIX HTTP: GET {url}", xbmc.LOGDEBUG)
        try:
            req = self._build_request(url, headers or {}, method="GET")
            with urllib.request.urlopen(req, timeout=timeout or 15) as resp:
                body = resp.read().decode("utf-8", errors="replace")
            if xbmc is not None:
                xbmc.log(
                    f"BDIX HTTP: GET {url} -> {len(body)} bytes", xbmc.LOGDEBUG
                )
            return True, body, None
        except (urllib.error.URLError, ValueError, OSError) as exc:
            if xbmc is not None:
                xbmc.log(f"BDIX HTTP: GET {url} FAILED: {exc}", xbmc.LOGWARNING)
            return False, "", str(exc)

    def head(self, url, timeout=None, headers=None):
        """Perform a HEAD request.

        Returns:
            (ok, status_code, error)
        """
        self._rate_limit()
        self._last_request = time.time()
        if xbmc is not None:
            xbmc.log(f"BDIX HTTP: HEAD {url}", xbmc.LOGDEBUG)
        try:
            req = self._build_request(url, headers or {}, method="HEAD")
            with urllib.request.urlopen(req, timeout=timeout or 10) as resp:
                if xbmc is not None:
                    xbmc.log(
                        f"BDIX HTTP: HEAD {url} -> {resp.status}", xbmc.LOGDEBUG
                    )
                return True, resp.status, None
        except (urllib.error.URLError, ValueError, OSError) as exc:
            if xbmc is not None:
                xbmc.log(f"BDIX HTTP: HEAD {url} FAILED: {exc}", xbmc.LOGWARNING)
            return False, 0, str(exc)

    def post(self, url, timeout=None, headers=None, json_data=None):
        """Perform a POST request with optional JSON body.

        Returns:
            (ok, body, error) where body is the decoded response text.
        """
        self._rate_limit()
        self._last_request = time.time()
        data = None
        if json_data is not None:
            data = json.dumps(json_data).encode("utf-8")
        if xbmc is not None:
            xbmc.log(f"BDIX HTTP: POST {url}", xbmc.LOGDEBUG)
        try:
            req = self._build_request(url, headers or {}, method="POST", data=data)
            with urllib.request.urlopen(req, timeout=timeout or 15) as resp:
                body = resp.read().decode("utf-8", errors="replace")
            if xbmc is not None:
                xbmc.log(
                    f"BDIX HTTP: POST {url} -> {len(body)} bytes", xbmc.LOGDEBUG
                )
            return True, body, None
        except (urllib.error.URLError, ValueError, OSError) as exc:
            if xbmc is not None:
                xbmc.log(f"BDIX HTTP: POST {url} FAILED: {exc}", xbmc.LOGWARNING)
            return False, "", str(exc)

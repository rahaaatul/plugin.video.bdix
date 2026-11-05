"""
BDIX Doctor — heals broken source URLs caused by renamed or moved files.

When a filename or folder name changes on the h5ai server, the database
still points to the old URL and playback fails.  The Doctor:

1. Scans every movie source and TV episode source in the database
2. For each URL, sends an HTTP HEAD request to see if the file still exists
3. If the file is gone, lists the parent folder and looks for a similar
   filename (same base name, ignoring extension and common suffixes)
4. If a match is found, updates the database URL so playback works again

Usage from Kodi addon:
    Runscript(plugin.video.bdix,action=doctor)

Or standalone:
    python3 doctor.py
"""

try:
    import requests
except ImportError:  # pragma: no cover - Kodi provides script.module.requests
    requests = None

if requests is not None:
    _DOCTOR_EXCEPTIONS = (requests.RequestException, ConnectionError, OSError)
else:
    _DOCTOR_EXCEPTIONS = (ConnectionError, OSError)

import re
import sys
import xbmc
import xbmcaddon
import xbmcvfs
from pathlib import Path

from resources.lib.core.http import HttpClient
from resources.lib.core.telemetry import log, log_exception, notify_info
from resources.lib.db.manager import DatabaseManager

DB_PATH = xbmcvfs.translatePath("special://temp/plugin.video.bdix")

# ------------------------------------------------------------------
# Filename similarity helpers
# ------------------------------------------------------------------

_NORMALISE_RE = re.compile(r"[^a-z0-9]")


def _normalise_name(name):
    """Lowercase and strip everything except alphanumerics for comparison."""
    return _NORMALISE_RE.sub("", name.lower())


def _similarity(a, b):
    """Simple similarity score: length of longest common substring / max length."""
    if not a or not b:
        return 0.0
    a_norm = _normalise_name(a)
    b_norm = _normalise_name(b)
    if not a_norm or not b_norm:
        return 0.0
    # Longest common substring (simple O(n*m) — fine for small lists)
    m, n = len(a_norm), len(b_norm)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    longest = 0
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if a_norm[i - 1] == b_norm[j - 1]:
                dp[i][j] = dp[i - 1][j - 1] + 1
                longest = max(longest, dp[i][j])
    return longest / max(m, n)


# ------------------------------------------------------------------
# HTTP existence check
# ------------------------------------------------------------------


def _url_exists(http_client, url, timeout=10):
    """Return True if the URL responds with 2xx (HEAD, fallback to GET)."""
    try:
        ok, _status, _err = http_client.head(url, timeout=timeout)
        if ok:
            return True
    except _DOCTOR_EXCEPTIONS as exc:
        log_exception("doctor._url_exists.head", exc, level=xbmc.LOGWARNING)
    # HEAD not allowed or non-2xx — try GET (cheap, discard body)
    try:
        ok, _body, _err = http_client.get(url, timeout=timeout)
        return ok
    except _DOCTOR_EXCEPTIONS as exc:
        log_exception("doctor._url_exists.get", exc, level=xbmc.LOGWARNING)
    return False


# ------------------------------------------------------------------
# Parent folder listing
# ------------------------------------------------------------------


def _list_parent_folder(http_client, url):
    """Return list of (filename, absolute_url) for files in the parent folder."""
    from urllib.parse import urlparse

    from resources.lib.scrape.providers.dhakaflix.crawler import _iter_links

    parsed = urlparse(url)
    parent_url = (
        parsed.scheme + "://" + parsed.netloc + parsed.path.rsplit("/", 1)[0] + "/"
    )

    ok, html, _err = http_client.get(parent_url)
    if not ok:
        return []

    files = []
    for link in _iter_links(html, parent_url):
        if link["is_folder"]:
            continue  # skip subfolders, we only want files
        files.append((link["display_name"], link["absolute_url"]))

    return files


# ------------------------------------------------------------------
# Doctor core
# ------------------------------------------------------------------


class Doctor:
    """Heals broken source URLs in the BDIX database."""

    def __init__(self, http_client, db, similarity_threshold=0.75):
        self.http = http_client
        self.db = db
        self.threshold = similarity_threshold
        self.results = {
            "checked": 0,
            "ok": 0,
            "broken": 0,
            "fixed": 0,
            "unfixed": 0,
            "details": [],
        }

    def run(self):
        """Scan all sources, heal broken URLs, return results dict."""
        self._heal_movie_sources()
        self._heal_tv_sources()
        return self.results

    def _heal_movie_sources(self):
        sources = self.db.get_all_movie_sources()
        for src in sources:
            self.results["checked"] += 1
            url = src["url"]
            if _url_exists(self.http, url):
                self.results["ok"] += 1
                continue

            self.results["broken"] += 1
            log(
                f"BDIX Doctor: broken movie URL: {url}",
                xbmc.LOGWARNING,
            )

            new_url = self._find_replacement(url, src["title"])
            if new_url:
                self.db.update_source_url(url, new_url)
                self.results["fixed"] += 1
                self.results["details"].append(
                    {
                        "type": "movie",
                        "title": src["title"],
                        "old_url": url,
                        "new_url": new_url,
                    }
                )
                log(
                    f"BDIX Doctor: fixed movie URL: {url} -> {new_url}",
                    xbmc.LOGINFO,
                )
            else:
                self.results["unfixed"] += 1
                self.results["details"].append(
                    {
                        "type": "movie",
                        "title": src["title"],
                        "old_url": url,
                        "new_url": None,
                    }
                )

    def _heal_tv_sources(self):
        sources = self.db.get_all_tv_sources()
        for src in sources:
            self.results["checked"] += 1
            url = src["url"]
            if _url_exists(self.http, url):
                self.results["ok"] += 1
                continue

            self.results["broken"] += 1
            log(
                "BDIX Doctor: broken TV URL: S{:02d}E{:02d} {}".format(
                    src["season"], src["episode"], url
                ),
                xbmc.LOGWARNING,
            )

            new_url = self._find_replacement(url, None)
            if new_url:
                self.db.update_source_url(url, new_url)
                self.results["fixed"] += 1
                self.results["details"].append(
                    {
                        "type": "tv",
                        "season": src["season"],
                        "episode": src["episode"],
                        "old_url": url,
                        "new_url": new_url,
                    }
                )
                log(
                    f"BDIX Doctor: fixed TV URL: {url} -> {new_url}",
                    xbmc.LOGINFO,
                )
            else:
                self.results["unfixed"] += 1
                self.results["details"].append(
                    {
                        "type": "tv",
                        "season": src["season"],
                        "episode": src["episode"],
                        "old_url": url,
                        "new_url": None,
                    }
                )

    def _find_replacement(self, broken_url, title_hint):
        """Look in the parent folder for a file similar to the broken one."""
        from urllib.parse import unquote, urlparse

        parsed = urlparse(broken_url)
        broken_name = unquote(parsed.path.rsplit("/", 1)[-1])

        files = _list_parent_folder(self.http, broken_url)
        if not files:
            return None

        best_match = None
        best_score = self.threshold

        for fname, furl in files:
            # Skip the broken file itself if it still appears in the listing
            if fname == broken_name:
                continue

            score = _similarity(broken_name, fname)
            if score > best_score:
                best_score = score
                best_match = furl

        return best_match


# ------------------------------------------------------------------
# Standalone / Kodi entry points
# ------------------------------------------------------------------


def run_doctor():
    """Entry point when called from Kodi addon (Runscript)."""
    try:
        from resources.lib.core.settings import _get_addon

        _addon = _get_addon()
        addon_dir = _addon.getAddonInfo("path") if _addon is not None else xbmcaddon.Addon().getAddonInfo("path")
    except Exception:
        addon_dir = xbmcaddon.Addon().getAddonInfo("path")
    sys.path.insert(0, addon_dir)

    # Mock Kodi modules not needed here — we use real xbmc/xbmcaddon
    db_manager = DatabaseManager(DB_PATH)
    Path(db_manager.movies_dir).parent.mkdir(parents=True, exist_ok=True)
    Path(db_manager.shows_dir).parent.mkdir(parents=True, exist_ok=True)

    http_client = HttpClient()
    db = db_manager

    doctor = Doctor(http_client, db)
    results = doctor.run()
    db.close_all()

    # Show results dialog
    msg = (
        "BDIX Doctor complete\n\n"
        "Checked: {}\n"
        "OK: {}\n"
        "Broken: {}\n"
        "Fixed: {}\n"
        "Unfixed: {}"
    ).format(
        results["checked"],
        results["ok"],
        results["broken"],
        results["fixed"],
        results["unfixed"],
    )
    notify_info("BDIX Doctor", msg)
    log(f"BDIX Doctor results: {results}", xbmc.LOGINFO)


if __name__ == "__main__":
    # Standalone mode — needs Kodi context, so just print usage
    print(
        "BDIX Doctor — run from within Kodi via Runscript(plugin.video.bdix,action=doctor)"
    )
    print("Or set DB_PATH and import Doctor directly.")

"""
Shared settings helpers for the BDIX addon.

Wraps xbmcaddon.Addon().getSetting() so the same logic isn't duplicated
across addon.py and service.py.
"""

import hashlib
import xbmc
import xbmcaddon


def _get_addon():
    """Lazily initialize and return the xbmcaddon.Addon instance."""
    return xbmcaddon.Addon()


def get_setting(addon, key, default=None):
    """Read a setting, falling back to default if missing/empty."""
    try:
        val = addon.getSetting(key)
        return val if val else default
    except OSError as exc:
        xbmc.log(
            f"BDIX: get_setting failed for key '{key}': {exc}",
            xbmc.LOGWARNING,
        )
        return default


def get_setting_int(addon, key, default):
    """Read a numeric setting as int."""
    try:
        return int(addon.getSetting(key) or default)
    except (TypeError, ValueError):
        return default


def get_servers(addon, key):
    """Parse comma-separated base URLs from a setting key."""
    raw = addon.getSetting(key) or ""
    return [u.strip() for u in raw.split(",") if u.strip()]


def pseudo_id(text: str) -> int:
    """Compute a stable pseudo ID from a string via MD5 hash.

    Returns a negative 32-bit integer derived from the first 8 hex chars
    of the MD5 digest of ``text``. Suitable as a fallback primary key
    when a real TMDB/TVDB id is unavailable.
    """
    return -abs(int(hashlib.md5(text.encode()).hexdigest()[:8], 16))

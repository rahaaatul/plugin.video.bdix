"""
Shared settings helpers for the BDIX addon.

Wraps xbmcaddon.Addon().getSetting() so the same logic isn't duplicated
across addon.py and service.py.
"""

import hashlib

try:
    import xbmc
except ImportError:  # pragma: no cover - only outside Kodi
    xbmc = None


try:
    import xbmcaddon
except ImportError:  # pragma: no cover - only outside Kodi
    xbmcaddon = None

from resources.lib.core.telemetry import log_exception

_ADDON_INSTANCE = None


def _get_addon():
    """Return a cached ``xbmcaddon.Addon`` instance.

    Constructing ``xbmcaddon.Addon()`` (and thus ``CAddonSettings``) on every
    call forces Kodi to re-parse the addon's setting definitions, which floods
    ``kodi.log`` with "trying to load setting definitions from old format..."
    and adds avoidable overhead. Cache the instance so definitions are loaded
    only once per process.
    """
    global _ADDON_INSTANCE
    if xbmcaddon is None:
        return None
    if _ADDON_INSTANCE is not None:
        return _ADDON_INSTANCE
    try:
        _ADDON_INSTANCE = xbmcaddon.Addon()
    except Exception as exc:
        log_exception("settings._get_addon", exc, level=xbmc.LOGWARNING)
        return None
    return _ADDON_INSTANCE


def is_debug_enabled(addon=None):
    """Return True if addon debug logging is enabled."""
    if addon is None:
        if xbmcaddon is None:
            return False
        try:
            addon = _get_addon()
        except Exception as exc:  # pragma: no cover - defensive outside Kodi
            log_exception("settings.is_debug_enabled", exc, level=xbmc.LOGWARNING)
            return False
    try:
        return str(addon.getSetting("debug")).lower() == "true"
    except Exception as exc:  # pragma: no cover - defensive outside Kodi
        log_exception("settings.is_debug_enabled", exc, level=xbmc.LOGWARNING)
        return False


def get_setting(addon, key, default=None):
    """Read a setting, falling back to default if missing/empty."""
    try:
        val = addon.getSetting(key)
        return val if val else default
    except Exception as exc:
        if xbmc is not None:
            xbmc.log(
                f"BDIX: get_setting failed for key '{key}': {exc}",
                xbmc.LOGWARNING,
            )
        return default


def get_setting_int(addon, key, default):
    """Read a numeric setting as int."""
    if addon is None:
        return default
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


# Hidden default API keys (verified via reference addons)
HIDDEN_TMDB_KEY = "f090bb54758cabf231fb605d3e3e0468"
HIDDEN_TVDB_KEY = "edae60dc-1b44-4bac-8db7-65c0aaf5258b"
HIDDEN_TVDB_PIN = "51bdbd35-bcd5-40d9-9bc3-788e24454baf"
HIDDEN_FANARTTV_KEY = "384afe262ee0962545a752ff340e3ce4"


def get_tmdb_api_key(addon=None):
    """Resolve TMDB API key: user override or hidden default."""
    if addon is not None:
        try:
            user_key = addon.getSetting("tmdb_api_key")
            if user_key:
                return user_key
        except Exception as exc:
            log_exception("settings.get_tmdb_api_key", exc, level=xbmc.LOGWARNING)
    return HIDDEN_TMDB_KEY


def get_tvdb_api_key(addon=None):
    """Resolve TVDB API key: user override or hidden default."""
    if addon is not None:
        try:
            user_key = addon.getSetting("tvdb_api_key")
            if user_key:
                return user_key
        except Exception as exc:
            log_exception("settings.get_tvdb_api_key", exc, level=xbmc.LOGWARNING)
    return HIDDEN_TVDB_KEY


def get_tvdb_api_pin(addon=None):
    """Resolve TVDB API pin: user override or hidden default."""
    if addon is not None:
        try:
            user_pin = addon.getSetting("tvdb_api_pin")
            if user_pin:
                return user_pin
        except Exception as exc:
            log_exception("settings.get_tvdb_api_pin", exc, level=xbmc.LOGWARNING)
    return HIDDEN_TVDB_PIN


def get_fanarttv_api_key(addon=None):
    """Resolve FanartTV API key: user override or hidden default."""
    if addon is not None:
        try:
            user_key = addon.getSetting("fanarttv_api_key")
            if user_key:
                return user_key
        except Exception as exc:
            log_exception("settings.get_fanarttv_api_key", exc, level=xbmc.LOGWARNING)
    return HIDDEN_FANARTTV_KEY


def _bool_setting(addon, key, default=False):
    if addon is None:
        if xbmcaddon is None:
            return default
        try:
            addon = _get_addon()
        except Exception as exc:
            log_exception("settings._bool_setting", exc, level=xbmc.LOGWARNING)
            return default
    try:
        return str(addon.getSetting(key)).lower() == "true"
    except Exception as exc:
        log_exception("settings._bool_setting", exc, level=xbmc.LOGWARNING)
        return default


def _set_bool_setting(addon, key, value):
    if xbmcaddon is None:
        return
    if addon is None:
        try:
            addon = _get_addon()
        except Exception as exc:
            log_exception("settings._set_bool_setting", exc, level=xbmc.LOGWARNING)
            return
    try:
        addon.setSetting(key, "true" if value else "false")
    except Exception as exc:
        log_exception("settings._set_bool_setting", exc, level=xbmc.LOGWARNING)


def is_startup_notifications_enabled(addon=None):
    return _bool_setting(addon, "startup_notifications", True)


def is_scraping_notifications_enabled(addon=None):
    return _bool_setting(addon, "scraping_notifications", True)


def is_connection_notifications_enabled(addon=None):
    return _bool_setting(addon, "connection_notifications", True)


def is_indexing_error_notifications_enabled(addon=None):
    return _bool_setting(addon, "indexing_error_notifications", True)


def get_scrape_notify_frequency(addon=None):
    if addon is None:
        if xbmcaddon is None:
            return "minimal"
        try:
            addon = _get_addon()
        except Exception as exc:
            log_exception("settings.get_scrape_notify_frequency", exc, level=xbmc.LOGWARNING)
            return "minimal"
    try:
        val = (addon.getSetting("scrape_notify_frequency") or "minimal").strip().lower()
    except Exception as exc:
        log_exception("settings.get_scrape_notify_frequency", exc, level=xbmc.LOGWARNING)
        return "minimal"
    return val if val in ("aggressive", "moderate", "minimal") else "minimal"


def get_scrape_notify_batch_size(addon=None):
    if addon is None:
        if xbmcaddon is None:
            return 10
        try:
            addon = _get_addon()
        except Exception as exc:
            log_exception("settings.get_scrape_notify_batch_size", exc, level=xbmc.LOGWARNING)
            return 10
    try:
        return int(addon.getSetting("scrape_notify_batch_size") or 10)
    except Exception as exc:
        log_exception("settings.get_scrape_notify_batch_size", exc, level=xbmc.LOGWARNING)
        return 10


def get_crawl_concurrency(addon=None):
    """Return number of servers to crawl in parallel (1-4)."""
    if addon is None:
        return 2
    return get_setting_int(addon, "crawl_concurrency", 2)


def get_metadata_concurrency(addon=None):
    """Return number of metadata lookups to run in parallel (1-10)."""
    if addon is None:
        return 4
    return get_setting_int(addon, "metadata_concurrency", 4)


def get_notification_cooldown(addon=None):
    """Return the per-key notification cooldown in seconds (default 300)."""
    if addon is None:
        return 300
    try:
        return int(addon.getSetting("notification_cooldown_seconds") or 300)
    except (TypeError, ValueError):
        return 300


def is_scrape_notify_movies(addon=None):
    return _bool_setting(addon, "scrape_notify_movies", True)


def is_scrape_notify_shows(addon=None):
    return _bool_setting(addon, "scrape_notify_shows", True)


def is_first_run_index_prompt_shown(addon=None):
    return _bool_setting(addon, "index_prompt_shown", False)


def mark_index_prompt_shown(addon, shown=True):
    _set_bool_setting(addon, "index_prompt_shown", shown)

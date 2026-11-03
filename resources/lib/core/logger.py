"""
Shared logging helper for the BDIX addon.
"""

try:
    import xbmc
except ImportError:
    xbmc = None

try:
    import xbmcaddon
except ImportError:
    xbmcaddon = None

try:
    from resources.lib.core.settings import is_debug_enabled as _settings_debug
except ImportError:  # pragma: no cover - only outside Kodi

    def _settings_debug(addon):  # type: ignore[no-redef]
        return False


def _addon_debug(addon):
    if addon is None:
        return False
    try:
        return _settings_debug(addon)
    except Exception:
        try:
            return str(addon.getSetting("debug")).lower() == "true"
        except Exception:
            return False


def is_debug_enabled(addon=None):
    if addon is None and xbmcaddon is not None:
        try:
            addon = xbmcaddon.Addon()
        except Exception:
            addon = None
    if _addon_debug(addon):
        return True
    return False


def log(msg, level=None, addon=None, prefix="BDIX"):
    if xbmc is None:
        return
    if level is None:
        level = getattr(xbmc, "LOGDEBUG", 0)
    debug_level = getattr(xbmc, "LOGDEBUG", 0)
    if level == debug_level and not is_debug_enabled(addon):
        return
    text = "{}: {}".format(prefix, msg) if prefix else str(msg)
    try:
        xbmc.log(text, level)
    except UnicodeEncodeError:
        try:
            xbmc.log(text.encode("utf-8", "ignore").decode("utf-8", "ignore"), level)
        except Exception:
            pass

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
    import xbmcgui
except ImportError:
    xbmcgui = None

import time as _time


def _settings_debug(addon):  # type: ignore[no-redef]
    try:
        from resources.lib.core.settings import is_debug_enabled as _sid
        return _sid(addon)
    except Exception:
        try:
            if addon is None:
                return False
            return str(addon.getSetting("debug")).lower() == "true"
        except Exception:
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
    msg_str = str(msg)
    if prefix and not msg_str.lstrip().startswith(prefix):
        text = "{}: {}".format(prefix, msg_str)
    else:
        text = msg_str
    try:
        xbmc.log(text, level)
    except UnicodeEncodeError:
        try:
            xbmc.log(text.encode("utf-8", "ignore").decode("utf-8", "ignore"), level)
        except Exception:
            pass

class AddonLogger:
    """Unified logger wrapping xbmc.log and xbmcgui notifications."""

    def __init__(self, addon_id="plugin.video.bdix", addon_name="BDIX", addon=None):
        self.addon_id = addon_id
        self.addon_name = addon_name
        self.addon = addon
        self.dialog = xbmcgui.Dialog() if xbmcgui is not None else None

    def log_and_notify(self, user_message, technical_details=None, level=None,
                       icon=None, time_ms=5000, notify=True):
        if level is None:
            level = getattr(xbmc, "LOGERROR", 3) if xbmc is not None else 3
        if icon is None and xbmcgui is not None:
            icon = getattr(xbmcgui, "NOTIFICATION_ERROR", 0)
        log_prefix = "[{}][{}] -> ".format(self.addon_id, level)
        full_log_msg = "{}{}".format(log_prefix, user_message)
        if technical_details:
            full_log_msg = "{} | Details: {}".format(full_log_msg, technical_details)
        log(full_log_msg, level=level, addon=self.addon, prefix="")
        if notify and self.dialog is not None:
            try:
                self.dialog.notification(
                    heading=self.addon_name,
                    message=user_message,
                    icon=icon if icon is not None else 0,
                    time=time_ms,
                    sound=True,
                )
            except Exception:
                pass

# --- Consolidated notification helpers (from notify.py) ---

_log = log
"""
Shared notification helper for the BDIX addon.
"""






_throttle_cache: dict[str, float] = {}


def _addon_name(addon=None):
    if addon is None and xbmcaddon is not None:
        try:
            addon = xbmcaddon.Addon()
        except Exception:
            addon = None
    if addon is not None:
        try:
            return addon.getAddonInfo("name")
        except Exception:
            pass
    return "BDIX"


def _default_icon():
    if xbmcgui is not None:
        return getattr(xbmcgui, "NOTIFICATION_INFO", 0)
    return 0


def notify(title=None, message="", icon=None, time=5000, sound=True,
           addon=None, throttle_key=None, throttle_seconds=0):
    if xbmcgui is None:
        return False
    if title is None:
        title = _addon_name(addon)

    if icon is None:
        icon = _default_icon()

    if throttle_key and throttle_seconds and throttle_seconds > 0:
        now = _time.time()
        last = _throttle_cache.get(throttle_key, 0)
        if now - last < throttle_seconds:
            return False
        _throttle_cache[throttle_key] = now

    try:
        dialog = xbmcgui.Dialog()
        dialog.notification(title, message, icon, time, sound)
        return True
    except Exception as exc:
        try:
            _log("notify failed: {}".format(exc),
                 level=getattr(xbmc, "LOGWARNING", 2) if xbmc else 2)
        except Exception:
            pass
        return False


def notify_info(title=None, message="", time=5000, sound=True, addon=None, **kw):
    icon = getattr(xbmcgui, "NOTIFICATION_INFO", 0) if xbmcgui is not None else 0
    return notify(title=title, message=message, icon=icon, time=time, sound=sound,
                  addon=addon, **kw)


def notify_warning(title=None, message="", time=5000, sound=True, addon=None, **kw):
    icon = getattr(xbmcgui, "NOTIFICATION_WARNING", 0) if xbmcgui is not None else 0
    return notify(title=title, message=message, icon=icon, time=time, sound=sound,
                  addon=addon, **kw)


def notify_error(title=None, message="", time=5000, sound=True, addon=None, **kw):
    icon = getattr(xbmcgui, "NOTIFICATION_ERROR", 0) if xbmcgui is not None else 0
    return notify(title=title, message=message, icon=icon, time=time, sound=sound,
                  addon=addon, **kw)


class ProgressOverlay:
    def __init__(self):
        self._dialog = None

    def create(self, heading="", message=""):
        if xbmcgui is None:
            return
        try:
            cls = getattr(xbmcgui, "DialogProgressBG", None)
            if cls is None:
                return
            self._dialog = cls()
            self._dialog.create(heading, message)
        except Exception as exc:
            try:
                _log("ProgressOverlay.create failed: {}".format(exc),
                     level=getattr(xbmc, "LOGWARNING", 2) if xbmc else 2)
            except Exception:
                pass
            self._dialog = None

    def update(self, percent=0, heading=None, message=None):
        if self._dialog is None:
            return
        try:
            self._dialog.update(int(percent), heading, message)
        except Exception as exc:
            try:
                _log("ProgressOverlay.update failed: {}".format(exc),
                     level=getattr(xbmc, "LOGWARNING", 2) if xbmc else 2)
            except Exception:
                pass

    def close(self):
        if self._dialog is None:
            return
        try:
            self._dialog.close()
        except Exception:
            pass


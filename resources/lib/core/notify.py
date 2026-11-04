"""
Shared notification helper for the BDIX addon.
"""

import time as _time

try:
    import xbmc
except ImportError:  # pragma: no cover
    xbmc = None

try:
    import xbmcgui
except ImportError:  # pragma: no cover
    xbmcgui = None

try:
    import xbmcaddon
except ImportError:  # pragma: no cover
    xbmcaddon = None

try:
    from resources.lib.core.logger import log as _log
except ImportError:  # pragma: no cover
    def _log(msg, level=None, addon=None, prefix="BDIX"):
        if xbmc is not None:
            try:
                xbmc.log("{}: {}".format(prefix, msg), level if level is not None else 0)
            except Exception:
                pass

_throttle_cache = {}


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

"""
Telemetry module for the BDIX addon.

Consolidates diagnostic logging (``xbmc.log``) and user notifications
(``xbmcgui.Dialog().notification`` on the main thread;
``xbmc.executebuiltin('Notification(...)')`` off the main thread) into a
single thread-safe module, plus ``log_exception()`` for full stack-trace
capture and ``log_and_notify()`` for correlated log + toast pairs.

Replaces ``resources/lib/core/logger.py`` and ``resources/lib/core/notify.py``.
"""

import threading
import time as _time
import traceback
import uuid
from typing import Any

try:
    import xbmc
except ImportError:  # pragma: no cover - only outside Kodi
    xbmc = None

try:
    import xbmcaddon
except ImportError:  # pragma: no cover - only outside Kodi
    xbmcaddon = None

try:
    import xbmcgui
except ImportError:  # pragma: no cover - only outside Kodi
    xbmcgui = None


def is_main_thread() -> bool:
    """Return True if called from the Kodi main (UI) thread."""
    return threading.current_thread() is threading.main_thread()


def _debug_enabled(addon: Any | None) -> bool:
    """Lazily consult settings.is_debug_enabled to avoid a circular import."""
    if addon is None and xbmcaddon is None:
        return False
    from resources.lib.core.settings import is_debug_enabled as _is_debug_enabled

    return _is_debug_enabled(addon)


def _addon_name(addon: Any | None) -> str:
    """Return the addon display name, defaulting to ``BDIX``."""
    if addon is None and xbmcaddon is not None:
        try:
            from resources.lib.core.settings import _get_addon

            addon = _get_addon()
        except Exception:
            addon = None
    if addon is not None:
        try:
            return addon.getAddonInfo("name")
        except Exception:
            pass
    return "BDIX"


def _cooldown(addon: Any | None, throttle_seconds: Any | None) -> int:
    """Resolve the effective throttle/cooldown seconds.

    An explicit ``throttle_seconds`` wins; otherwise the
    ``notification_cooldown_seconds`` setting (default 300s) is used.
    """
    if throttle_seconds is not None:
        try:
            return int(throttle_seconds)
        except (TypeError, ValueError):
            pass
    if addon is None:
        return 300
    from resources.lib.core.settings import get_notification_cooldown as _get_cooldown

    try:
        return int(_get_cooldown(addon) or 300)
    except (TypeError, ValueError):
        return 300


def log(msg: str, level: int | None = None, addon: Any | None = None, prefix: str = "BDIX") -> None:
    """Write a diagnostic line to kodi.log.

    LOGDEBUG is suppressed unless the addon debug setting is enabled.
    LOGWARNING/LOGERROR are always written.  The message is prefixed with
    ``BDIX:`` unless it already starts with that prefix.
    """
    if xbmc is None:
        return
    if level is None:
        level = getattr(xbmc, "LOGINFO", 1)
    debug_level = getattr(xbmc, "LOGDEBUG", 0)
    if level == debug_level and not _debug_enabled(addon):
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


def log_exception(
    context: str, exc: BaseException, level: int | None = None, addon: Any | None = None
) -> None:
    """Log ``context``, the exception, and a full stack trace to kodi.log.

    Must be called inside an ``except`` block so that
    ``traceback.format_exc()`` captures the current exception stack.
    """
    if level is None:
        level = getattr(xbmc, "LOGERROR", 3) if xbmc is not None else 3
    tb = traceback.format_exc()
    log("{}: {}\n{}".format(context, exc, tb), level=level, addon=addon)


class Notifier:
    """Thread-safe notification delivery with per-key cooldown throttling."""

    def __init__(self) -> None:
        self._throttle_cache: dict[str, float] = {}
        self._lock = threading.Lock()

    def notify(
        self,
        message: str,
        title: str | None = None,
        icon: int | None = None,
        time: int = 5000,
        sound: bool = True,
        throttle_key: str | None = None,
        throttle_seconds: int | None = None,
        addon: Any | None = None,
        **kw: Any,
    ) -> bool:
        """Show a notification toast.

        On the main thread uses ``xbmcgui.Dialog().notification``; off the
        main thread uses ``xbmc.executebuiltin('Notification(...)')`` which
        is thread-safe but lacks icon/sound support.

        Returns True if the notification was sent, False if throttled.
        """
        if xbmcgui is None:
            return False
        if title is None:
            title = _addon_name(addon)
        if icon is None:
            icon = getattr(xbmcgui, "NOTIFICATION_INFO", 0)

        if throttle_key is not None:
            cooldown = _cooldown(addon, throttle_seconds)
            now = _time.time()
            with self._lock:
                last = self._throttle_cache.get(throttle_key, 0.0)
                if now - last < cooldown:
                    return False
                self._throttle_cache[throttle_key] = now

        try:
            if is_main_thread():
                dialog = xbmcgui.Dialog()
                dialog.notification(title, message, icon, time, sound)
            else:
                xbmc.executebuiltin("Notification(%s,%s,%d,%s)" % (title, message, time, ""))
            return True
        except Exception:
            try:
                log(
                    "notify failed",
                    level=getattr(xbmc, "LOGWARNING", 2) if xbmc else 2,
                    addon=addon,
                )
            except Exception:
                pass
            return False


_notifier = Notifier()


def notify(
    message: str,
    title: str | None = None,
    addon: Any | None = None,
    icon: int | None = None,
    time: int = 5000,
    sound: bool = True,
    throttle_key: str | None = None,
    throttle_seconds: int | None = None,
    **kw: Any,
) -> bool:
    """Send a user-facing notification toast.

    ``title`` defaults to the addon name (``BDIX``).  ``throttle_seconds``
    defaults to the ``notification_cooldown_seconds`` setting (300s) when a
    ``throttle_key`` is given and ``throttle_seconds`` is not explicitly set.
    """
    return _notifier.notify(
        message=message,
        title=title,
        addon=addon,
        icon=icon,
        time=time,
        sound=sound,
        throttle_key=throttle_key,
        throttle_seconds=throttle_seconds,
        **kw,
    )


def notify_info(
    message: str,
    title: str | None = None,
    addon: Any | None = None,
    time: int = 5000,
    sound: bool = True,
    **kw: Any,
) -> bool:
    """Send an info notification toast (``NOTIFICATION_INFO`` icon)."""
    icon = getattr(xbmcgui, "NOTIFICATION_INFO", 0) if xbmcgui is not None else 0
    return _notifier.notify(
        message=message,
        title=title,
        addon=addon,
        icon=icon,
        time=time,
        sound=sound,
        **kw,
    )


def notify_warning(
    message: str,
    title: str | None = None,
    addon: Any | None = None,
    time: int = 5000,
    sound: bool = True,
    **kw: Any,
) -> bool:
    """Send a warning notification toast (``NOTIFICATION_WARNING`` icon)."""
    icon = getattr(xbmcgui, "NOTIFICATION_WARNING", 0) if xbmcgui is not None else 0
    return _notifier.notify(
        message=message,
        title=title,
        addon=addon,
        icon=icon,
        time=time,
        sound=sound,
        **kw,
    )


def notify_error(
    message: str,
    title: str | None = None,
    addon: Any | None = None,
    time: int = 5000,
    sound: bool = True,
    **kw: Any,
) -> bool:
    """Send an error notification toast (``NOTIFICATION_ERROR`` icon)."""
    icon = getattr(xbmcgui, "NOTIFICATION_ERROR", 0) if xbmcgui is not None else 0
    return _notifier.notify(
        message=message,
        title=title,
        addon=addon,
        icon=icon,
        time=time,
        sound=sound,
        **kw,
    )


def log_and_notify(
    user_message: str,
    technical_details: str | None = None,
    level: int | None = None,
    addon: Any | None = None,
    notify: bool = True,
    throttle_key: str | None = None,
    throttle_seconds: int | None = None,
    **kw: Any,
) -> None:
    """Log a message and optionally show a correlated notification toast.

    A correlation ID is prepended to the log message (before the ``BDIX:``
    prefix) and appended to the notification message, so the same event can
    be traced in both ``kodi.log`` and the on-screen toast.
    """
    corr_id = uuid.uuid4().hex[:8]
    log_msg = "[CORR:{}] {}".format(corr_id, user_message)
    if technical_details is not None:
        log_msg = "{} | Details: {}".format(log_msg, technical_details)
    log(log_msg, level=level, addon=addon)
    if notify and xbmcgui is not None:
        title = _addon_name(addon)
        notif_msg = "{} [CORR:{}]".format(user_message, corr_id)
        _notifier.notify(
            message=notif_msg,
            title=title,
            addon=addon,
            throttle_key=throttle_key,
            throttle_seconds=throttle_seconds,
            **kw,
        )


class ProgressOverlay:
    """Background progress overlay using ``DialogProgressBG`` (thread-safe)."""

    def __init__(self) -> None:
        self._dialog: Any = None

    def create(self, heading: str = "", message: str = "") -> None:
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
                log(
                    "ProgressOverlay.create failed: {}".format(exc),
                    level=getattr(xbmc, "LOGWARNING", 2) if xbmc else 2,
                )
            except Exception:
                pass
            self._dialog = None

    def update(
        self, percent: int = 0, heading: str | None = None, message: str | None = None
    ) -> None:
        if self._dialog is None:
            return
        try:
            self._dialog.update(int(percent), heading, message)
        except Exception as exc:
            try:
                log(
                    "ProgressOverlay.update failed: {}".format(exc),
                    level=getattr(xbmc, "LOGWARNING", 2) if xbmc else 2,
                )
            except Exception:
                pass

    def close(self) -> None:
        if self._dialog is None:
            return
        try:
            self._dialog.close()
        except Exception:
            pass

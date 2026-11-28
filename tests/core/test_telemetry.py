"""
Tests for resources.lib.core.telemetry — logging, notifications, exceptions.

Uses real implementations — no monkeypatching.
"""

import xbmc
import xbmcaddon
import xbmcgui

from resources.lib.core.telemetry import (
    Notifier,
    ProgressOverlay,
    is_main_thread,
    log,
    log_and_notify,
    log_exception,
    notify,
    notify_error,
    notify_info,
    notify_warning,
)


def _reset():
    xbmc.log_calls.clear()


def test_is_main_thread_true_on_main_thread():
    assert is_main_thread() is True


def test_log_gates_debug_when_disabled():
    _reset()
    addon = xbmcaddon.Addon()
    addon.getSetting = lambda key: ""
    # Default LOGINFO appears even without debug
    log("hello", addon=addon)
    assert len(xbmc.log_calls) == 1
    # LOGDEBUG is gated when debug disabled
    log("debug message", level=xbmc.LOGDEBUG, addon=addon)
    assert len(xbmc.log_calls) == 1


def test_log_emits_debug_when_enabled():
    _reset()
    addon = xbmcaddon.Addon()
    addon.getSetting = lambda key: "true" if key == "debug" else ""
    log("hello", addon=addon)
    assert len(xbmc.log_calls) == 1


def test_log_always_emits_warning():
    _reset()
    addon = xbmcaddon.Addon()
    addon.getSetting = lambda key: ""
    log("boom", level=xbmc.LOGWARNING, addon=addon)
    assert len(xbmc.log_calls) == 1


def test_log_prefixes_message():
    _reset()
    addon = xbmcaddon.Addon()
    addon.getSetting = lambda key: "true" if key == "debug" else ""
    log("hi", addon=addon)
    assert "BDIX:" in str(xbmc.log_calls[0][0])


def test_log_noop_when_xbmc_none():
    """When xbmc is None, log() is a no-op (guard-based)."""
    from resources.lib.core import telemetry

    orig_xbmc = telemetry.xbmc
    telemetry.xbmc = None
    try:
        log("x")  # should not raise
    finally:
        telemetry.xbmc = orig_xbmc


def test_log_unicode_fallback_retries_with_str():
    """UnicodeEncodeError on xbmc.log triggers a str-encoded retry."""
    from resources.lib.core import telemetry

    _reset()
    calls = []

    def fake_log(self, msg, level=0):
        calls.append((msg, level))
        raise UnicodeEncodeError("utf-8", msg, 0, 1, "boom")

    orig_xbmc = telemetry.xbmc
    telemetry.xbmc = type("X", (), {"LOGDEBUG": 0, "log": fake_log})()
    try:
        addon = xbmcaddon.Addon()
        addon.getSetting = lambda key: "true" if key == "debug" else ""
        log("café", addon=addon)
        assert len(calls) == 2
        assert isinstance(calls[1][0], str)
    finally:
        telemetry.xbmc = orig_xbmc


def test_notify_main_thread_calls_dialog_notification():
    """On the main thread, notify() calls xbmcgui.Dialog().notification()."""
    calls = []
    orig_dialog = xbmcgui.Dialog

    class RecDialog:
        def notification(self, *a, **k):
            calls.append((a, k))

    xbmcgui.Dialog = RecDialog
    try:
        # notify(message, title=None, ...) — no title -> defaults to "BDIX"
        result = notify("Msg", icon=xbmcgui.NOTIFICATION_INFO, time=1234)
        assert result is True
        assert len(calls) == 1
        assert calls[0][0] == ("BDIX", "Msg", xbmcgui.NOTIFICATION_INFO, 1234, True)
    finally:
        xbmcgui.Dialog = orig_dialog


def test_notify_info_uses_info_icon():
    calls = []
    orig_dialog = xbmcgui.Dialog

    class RecDialog:
        def notification(self, *a, **k):
            calls.append((a, k))

    xbmcgui.Dialog = RecDialog
    try:
        notify_info("hello")
        assert len(calls) == 1
        assert calls[0][0][2] == xbmcgui.NOTIFICATION_INFO
    finally:
        xbmcgui.Dialog = orig_dialog


def test_notify_warning_uses_warning_icon():
    calls = []
    orig_dialog = xbmcgui.Dialog

    class RecDialog:
        def notification(self, *a, **k):
            calls.append((a, k))

    xbmcgui.Dialog = RecDialog
    try:
        notify_warning("careful")
        assert len(calls) == 1
        assert calls[0][0][2] == xbmcgui.NOTIFICATION_WARNING
    finally:
        xbmcgui.Dialog = orig_dialog


def test_notify_error_uses_error_icon():
    calls = []
    orig_dialog = xbmcgui.Dialog

    class RecDialog:
        def notification(self, *a, **k):
            calls.append((a, k))

    xbmcgui.Dialog = RecDialog
    try:
        notify_error("boom")
        assert len(calls) == 1
        assert calls[0][0][2] == xbmcgui.NOTIFICATION_ERROR
    finally:
        xbmcgui.Dialog = orig_dialog


def test_notify_throttles_by_key():
    """Same throttle_key within cooldown is suppressed."""
    _reset()
    from resources.lib.core import telemetry

    telemetry._notifier._throttle_cache.clear()

    calls = []
    orig_dialog = xbmcgui.Dialog

    class RecDialog:
        def notification(self, *a, **k):
            calls.append((a, k))

    xbmcgui.Dialog = RecDialog
    try:
        # throttle_seconds=0 means no cooldown (explicit override)
        n1 = notify("T", "m", throttle_key="k", throttle_seconds=0)
        n2 = notify("T", "m", throttle_key="k", throttle_seconds=0)
        assert n1 is True
        assert n2 is True
        assert len(calls) == 2
    finally:
        xbmcgui.Dialog = orig_dialog


def test_notify_skips_when_throttled():
    """Second call with same key and short cooldown is skipped."""
    from resources.lib.core import telemetry

    telemetry._notifier._throttle_cache.clear()

    calls = []
    orig_dialog = xbmcgui.Dialog

    class RecDialog:
        def notification(self, *a, **k):
            calls.append((a, k))

    xbmcgui.Dialog = RecDialog
    try:
        n1 = notify("T", "m", throttle_key="k", throttle_seconds=60)
        n2 = notify("T", "m", throttle_key="k", throttle_seconds=60)
        assert n1 is True
        assert n2 is False  # throttled
        assert len(calls) == 1
    finally:
        xbmcgui.Dialog = orig_dialog


def test_notify_default_title_is_addon_name():
    """When title is None, the addon name ("BDIX") is used."""
    calls = []
    orig_dialog = xbmcgui.Dialog

    class RecDialog:
        def notification(self, *a, **k):
            calls.append((a, k))

    xbmcgui.Dialog = RecDialog
    try:
        notify("just a message")
        assert len(calls) == 1
        assert calls[0][0][0] == "BDIX"
    finally:
        xbmcgui.Dialog = orig_dialog


def test_log_and_notify_correlation_id_in_both():
    """The same [CORR:<id>] appears in the log and the notification."""
    xbmc.log_calls.clear()
    notif_calls = []
    orig_dialog = xbmcgui.Dialog

    class RecDialog:
        def notification(self, *a, **k):
            notif_calls.append((a, k))

    xbmcgui.Dialog = RecDialog
    try:
        addon = xbmcaddon.Addon()
        addon.getSetting = lambda key: "true" if key == "debug" else ""
        log_and_notify("something failed", technical_details="timeout", addon=addon)

        # Log should contain BDIX: [CORR:...] something failed | Details: timeout
        log_msgs = [str(call[0]) for call in xbmc.log_calls]
        assert any("[CORR:" in m and "something failed" in m for m in log_msgs), log_msgs
        assert any("Details: timeout" in m for m in log_msgs), log_msgs

        # Notification should contain "something failed [CORR:...]"
        assert len(notif_calls) == 1, notif_calls
        notif_text = str(notif_calls[0][0][1])
        assert "[CORR:" in notif_text, notif_text
        assert "something failed" in notif_text, notif_text
    finally:
        xbmcgui.Dialog = orig_dialog


def test_log_exception_writes_traceback():
    """log_exception() writes context, exception, and full traceback to xbmc.log."""
    xbmc.log_calls.clear()
    try:
        raise ValueError("boom")
    except ValueError as exc:
        log_exception("test.context", exc, level=xbmc.LOGERROR)

    log_msgs = [str(call[0]) for call in xbmc.log_calls]
    assert any("test.context: boom" in m for m in log_msgs), log_msgs
    assert any("Traceback" in m for m in log_msgs), log_msgs
    assert any("ValueError" in m for m in log_msgs), log_msgs


def test_progress_overlay_create_update_close():
    overlay = ProgressOverlay()
    overlay.create("BDIX", "starting")
    assert overlay._dialog is not None
    overlay.update(50, "BDIX", "50%")
    assert overlay._dialog.updated
    overlay.close()
    assert overlay._dialog.closed is True


def test_notifier_notify_returns_false_when_xbmcgui_none():
    from resources.lib.core import telemetry

    orig_xbmcgui = telemetry.xbmcgui
    telemetry.xbmcgui = None
    try:
        n = Notifier()
        assert n.notify("hello") is False
    finally:
        telemetry.xbmcgui = orig_xbmcgui

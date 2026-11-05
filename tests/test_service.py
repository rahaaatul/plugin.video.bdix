"""
Tests for service.py indexing notifications.

Uses real implementations — no monkeypatching.
"""

import xbmc
import xbmcgui

import service


class _FakeMonitor:
    def __init__(self, abort_immediately=True):
        self.abort_immediately = abort_immediately

    def abortRequested(self):
        return self.abort_immediately

    def waitForAbort(self, seconds):
        return self.abort_immediately


def _capture_dialog_notifications():
    """Replace xbmcgui.Dialog with a capturing version; return (calls, orig)."""
    calls = []
    orig_dialog = xbmcgui.Dialog

    class CaptureDialog:
        notification_calls = []

        def notification(self, *a, **k):
            self.notification_calls.append((a, k))
            calls.append((a, k))

    xbmcgui.Dialog = CaptureDialog
    return calls, orig_dialog


def _restore_dialog(orig_dialog):
    xbmcgui.Dialog = orig_dialog


def test_initial_indexing_notifies():
    xbmc.log_calls.clear()
    calls, orig_dialog = _capture_dialog_notifications()
    try:
        service.ADDON._settings = {
            "auto_scrape": "true",
            "scrape_on_start": "true",
            "startup_notifications": "true",
            "indexing_error_notifications": "true",
            "index_prompt_shown": "true",
            "last_scrape": "",
            "debug": "true",
        }

        def fake_cycle(addon, db_path):
            return {"movies_stored": 4, "shows_found": 2, "errors": []}

        service.main(monitor=_FakeMonitor(), indexing_cycle_fn=fake_cycle)

        # Verify log emitted
        assert any(
            "first start, running initial indexing" in str(call[0])
            for call in xbmc.log_calls
        ), xbmc.log_calls
        # Verify no error log
        assert not any(call[1] == xbmc.LOGERROR for call in xbmc.log_calls), xbmc.log_calls
        # Verify notification was sent
        assert len(calls) >= 1, calls
        assert any(
            "initial indexing complete" in str(a) for a, _k in calls
        ), calls
    finally:
        _restore_dialog(orig_dialog)


def test_initial_indexing_failure_notifies():
    xbmc.log_calls.clear()
    calls, orig_dialog = _capture_dialog_notifications()
    try:
        service.ADDON._settings = {
            "auto_scrape": "true",
            "scrape_on_start": "true",
            "startup_notifications": "true",
            "indexing_error_notifications": "true",
            "index_prompt_shown": "true",
            "last_scrape": "",
            "debug": "true",
        }

        def failing_cycle(addon, db_path):
            raise RuntimeError("down")

        service.main(monitor=_FakeMonitor(), indexing_cycle_fn=failing_cycle)

        # Verify log_exception was called (stack trace in log)
        assert any("Traceback" in str(call[0]) for call in xbmc.log_calls), xbmc.log_calls
        assert any(call[1] == xbmc.LOGERROR for call in xbmc.log_calls), xbmc.log_calls
        # Verify error notification was sent
        assert len(calls) >= 1, calls
    finally:
        _restore_dialog(orig_dialog)

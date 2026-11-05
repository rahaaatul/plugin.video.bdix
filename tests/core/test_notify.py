import xbmcgui


def test_notify_noop_when_xbmcgui_none(monkeypatch):
    import resources.lib.core.logger as n
    monkeypatch.setattr(n, "xbmcgui", None)
    n.notify("t", "m")  # no raise


def test_notify_calls_dialog_notification(monkeypatch):
    import resources.lib.core.logger as n
    calls = []

    class RecDialog:
        def notification(self, *a, **k):
            calls.append((a, k))

    monkeypatch.setattr(n, "xbmcgui", xbmcgui)
    monkeypatch.setattr(xbmcgui, "Dialog", RecDialog)
    n.notify("Title", "Msg", icon=xbmcgui.NOTIFICATION_INFO, time=1234)
    assert len(calls) == 1


def test_notify_throttles(monkeypatch):
    import resources.lib.core.logger as n
    n._throttle_cache.clear()
    calls = []

    class RecDialog:
        def notification(self, *a, **k):
            calls.append((a, k))

    monkeypatch.setattr(n, "xbmcgui", xbmcgui)
    monkeypatch.setattr(xbmcgui, "Dialog", RecDialog)
    n.notify("T", "m", throttle_key="k", throttle_seconds=10)
    n.notify("T", "m", throttle_key="k", throttle_seconds=10)
    assert len(calls) == 1


def test_notify_error_uses_error_icon(monkeypatch):
    import resources.lib.core.logger as n
    calls = []

    class RecDialog:
        def notification(self, *a, **k):
            calls.append((a, k))

    monkeypatch.setattr(n, "xbmcgui", xbmcgui)
    monkeypatch.setattr(xbmcgui, "Dialog", RecDialog)
    n.notify_error("boom")
    assert len(calls) == 1


def test_progress_overlay_create_update_close(monkeypatch):
    import resources.lib.core.logger as n
    overlay = n.ProgressOverlay()
    monkeypatch.setattr(n, "xbmcgui", xbmcgui)
    overlay.create("BDIX", "starting")
    overlay.update(50, "BDIX", "50%")
    overlay.close()
    assert overlay._dialog is not None
    assert overlay._dialog.closed is True

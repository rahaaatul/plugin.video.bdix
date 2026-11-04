"""
Tests for service.py indexing notifications.
"""

import service


class _FakeMonitor:
    def __init__(self, abort_immediately=True):
        self.abort_immediately = abort_immediately

    def abortRequested(self):
        return self.abort_immediately

    def waitForAbort(self, seconds):
        return self.abort_immediately


def _install(monkeypatch, stats, calls):
    def fake_info(title, message=""):
        calls["info"].append((title, message))

    def fake_error(title, message=""):
        calls["error"].append((title, message))

    monkeypatch.setattr(service, "notify_info", fake_info)
    monkeypatch.setattr(service, "notify_error", fake_error)
    monkeypatch.setattr(service, "run_indexing_cycle", lambda addon, db_path: stats)
    monkeypatch.setattr(service.xbmc, "Monitor", _FakeMonitor, raising=False)
    monkeypatch.setattr(service, "parse_interval_setting", lambda t, v: ("hours", 6))


def test_initial_indexing_notifies(monkeypatch):
    calls = {"info": [], "error": []}
    _install(monkeypatch, {"movies_stored": 4, "shows_found": 2, "errors": []}, calls)

    service.ADDON._settings = {
        "auto_scrape": "true",
        "scrape_on_start": "true",
        "startup_notifications": "true",
        "indexing_error_notifications": "true",
        "index_prompt_shown": "true",
        "last_scrape": "",
    }

    service.main()

    assert any("initial indexing complete" in (t + " " + m) for t, m in calls["info"]), calls
    assert calls["error"] == []


def test_initial_indexing_failure_notifies(monkeypatch):
    calls = {"info": [], "error": []}

    def failing_cycle(addon, db_path):
        raise RuntimeError("down")

    def fake_info(title, message=""):
        calls["info"].append((title, message))

    def fake_error(title, message=""):
        calls["error"].append((title, message))

    monkeypatch.setattr(service, "notify_info", fake_info)
    monkeypatch.setattr(service, "notify_error", fake_error)
    monkeypatch.setattr(service, "run_indexing_cycle", failing_cycle)
    monkeypatch.setattr(service.xbmc, "Monitor", _FakeMonitor, raising=False)
    monkeypatch.setattr(service, "parse_interval_setting", lambda t, v: ("hours", 6))

    service.ADDON._settings = {
        "auto_scrape": "true",
        "scrape_on_start": "true",
        "startup_notifications": "true",
        "indexing_error_notifications": "true",
        "index_prompt_shown": "true",
        "last_scrape": "",
    }

    service.main()

    assert any("initial indexing failed" in (t + " " + m) for t, m in calls["error"]), calls

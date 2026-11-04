"""
Tests for resources/lib.scrape.service_cycle.run_indexing_cycle stats handling.
"""

from resources.lib.scrape.service_cycle import run_indexing_cycle


class _FakeDB:
    def close_all(self):
        pass


def test_run_indexing_cycle_returns_stats(monkeypatch):
    import resources.lib.scrape.service_cycle as sc

    monkeypatch.setattr(sc, "DatabaseManager", lambda db_path: _FakeDB())
    monkeypatch.setattr(
        sc,
        "run_universal_pipeline",
        lambda **kwargs: {
            "servers_scraped": 3,
            "movies_stored": 10,
            "shows_found": 5,
            "errors": [],
        },
    )

    class FakeAddon:
        def __init__(self):
            self.settings = {}

        def getSetting(self, key):
            return self.settings.get(key, "")

        def setSetting(self, key, value):
            self.settings[key] = value

    addon = FakeAddon()
    stats = run_indexing_cycle(addon, "/tmp/db")

    assert stats["servers_scraped"] == 3
    assert stats["movies_stored"] == 10
    assert stats["shows_found"] == 5
    assert addon.settings["scrape_complete"] == "true"
    assert "last_scrape" in addon.settings


def test_run_indexing_cycle_records_errors(monkeypatch):
    import resources.lib.scrape.service_cycle as sc

    monkeypatch.setattr(sc, "DatabaseManager", lambda db_path: _FakeDB())
    monkeypatch.setattr(
        sc,
        "run_universal_pipeline",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("boom")),
    )

    class FakeAddon:
        def __init__(self):
            self.settings = {}

        def getSetting(self, key):
            return self.settings.get(key, "")

        def setSetting(self, key, value):
            self.settings[key] = value

    addon = FakeAddon()
    stats = run_indexing_cycle(addon, "/tmp/db")

    assert "boom" in stats["errors"]
    assert addon.settings["scrape_complete"] == "false"

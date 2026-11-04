"""
Tests for addon.py first-run sticky indexing prompt.
"""

import xbmcgui

import addon


def _patch_dialog(choice):
    called = {"flag": False}

    class D:
        def yesno(self, *a, **k):
            called["flag"] = True
            return choice

    return D, called


def test_yes_prompt_enables_indexing(monkeypatch):
    D, called = _patch_dialog(True)
    monkeypatch.setattr(xbmcgui, "Dialog", D)

    addon.ADDON._settings = {}
    result = addon.maybe_prompt_indexing(1, "base")

    assert result is True
    assert called["flag"] is True
    assert addon.ADDON.getSetting("auto_scrape") == "true"
    assert addon.ADDON.getSetting("scrape_on_start") == "true"
    assert addon.ADDON.getSetting("index_prompt_shown") == "true"


def test_no_prompt_disables_indexing(monkeypatch):
    D, called = _patch_dialog(False)
    monkeypatch.setattr(xbmcgui, "Dialog", D)

    addon.ADDON._settings = {}
    result = addon.maybe_prompt_indexing(1, "base")

    assert result is False
    assert called["flag"] is True
    assert addon.ADDON.getSetting("auto_scrape") == "false"
    assert addon.ADDON.getSetting("scrape_on_start") == "false"
    assert addon.ADDON.getSetting("index_prompt_shown") == "true"


def test_prompt_is_sticky(monkeypatch):
    addon.ADDON._settings = {
        "index_prompt_shown": "true",
        "auto_scrape": "false",
        "scrape_on_start": "false",
    }

    class BoomDialog:
        def yesno(self, *a, **k):
            raise AssertionError("yesno should not be called when prompt already shown")

    monkeypatch.setattr(xbmcgui, "Dialog", BoomDialog)

    result = addon.maybe_prompt_indexing(1, "base")
    assert result is True
    assert addon.ADDON.getSetting("auto_scrape") == "false"

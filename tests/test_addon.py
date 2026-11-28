"""
Tests for addon.py first-run sticky indexing prompt and UniqueID priority.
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
    assert addon.ADDON.getSetting("auto_index") == "true"
    assert addon.ADDON.getSetting("index_on_start") == "true"
    assert addon.ADDON.getSetting("index_prompt_shown") == "true"


def test_no_prompt_disables_indexing(monkeypatch):
    D, called = _patch_dialog(False)
    monkeypatch.setattr(xbmcgui, "Dialog", D)

    addon.ADDON._settings = {}
    result = addon.maybe_prompt_indexing(1, "base")

    assert result is False
    assert called["flag"] is True
    assert addon.ADDON.getSetting("auto_index") == "false"
    assert addon.ADDON.getSetting("index_on_start") == "false"
    assert addon.ADDON.getSetting("index_prompt_shown") == "true"


def test_prompt_is_sticky(monkeypatch):
    addon.ADDON._settings = {
        "index_prompt_shown": "true",
        "auto_index": "false",
        "index_on_start": "false",
    }

    class BoomDialog:
        def yesno(self, *a, **k):
            raise AssertionError("yesno should not be called when prompt already shown")

    monkeypatch.setattr(xbmcgui, "Dialog", BoomDialog)

    result = addon.maybe_prompt_indexing(1, "base")
    assert result is True
    assert addon.ADDON.getSetting("auto_index") == "false"


def test_browse_movies_anidb_uniqueid_priority(monkeypatch, tmp_path):
    """Anime movie exposes UniqueID.anidb first, then anilist, mal, tmdb, tvdb."""
    from resources.lib.db.manager import DatabaseManager

    # Build a test DB with an anime movie that has all ID types
    db = DatabaseManager(str(tmp_path / "test_uniqueid.db"))
    movie_id = db.upsert_media(
        tmdb_id=550,
        tvdb_id=999,
        title="Test Anime Movie",
        year=2020,
        anime=1,
        anidb_id="12345",
        anilist_id="67890",
        mal_id="11111",
    )
    db.add_source(
        media_id=movie_id,
        year=2020,
        server="test-server",
        path="/anime/test.mkv",
        url="http://test-server/anime/test.mkv",
        quality="720p",
    )

    captured_uniqueids = []

    class MockInfoTag:
        def __init__(self):
            self.calls = []

        def setUniqueIDs(self, ids, default_id):
            self.calls.append((dict(ids), default_id))
            captured_uniqueids.append((dict(ids), default_id))

        def __getattr__(self, name):
            def noop(*a, **k):
                pass

            return noop

    class MockListItem:
        def __init__(self, label="", path=""):
            self.label = label
            self.path = path
            self.properties = {}
            self.info = {}
            self.art = {}
            self.mimetype = None
            self.infotag = MockInfoTag()

        def setProperty(self, k, v):
            self.properties[k] = v

        def setInfo(self, t, d):
            self.info = d

        def setArt(self, d):
            self.art = d

        def setMimeType(self, m):
            self.mimetype = m

        def getVideoInfoTag(self):
            return self.infotag

    monkeypatch.setattr(xbmcgui, "ListItem", MockListItem)

    captured_dir_items = []

    class MockPlugin:
        def setContent(self, *a, **k):
            pass

        def addSortMethod(self, *a, **k):
            pass

        def addDirectoryItem(self, handle, url, listitem, isFolder):
            captured_dir_items.append(listitem)

        def endOfDirectory(self, *a, **k):
            pass

        def setResolvedUrl(self, *a, **k):
            pass

    monkeypatch.setattr(addon.xbmcplugin, "addDirectoryItem", MockPlugin().addDirectoryItem)
    monkeypatch.setattr(addon.xbmcplugin, "setContent", MockPlugin().setContent)
    monkeypatch.setattr(addon.xbmcplugin, "addSortMethod", MockPlugin().addSortMethod)
    monkeypatch.setattr(addon.xbmcplugin, "endOfDirectory", MockPlugin().endOfDirectory)
    monkeypatch.setattr(addon.xbmc, "executebuiltin", lambda *a, **k: None)

    # Disable auto-indexing
    addon.ADDON._settings = {"index_on_start": "false"}
    monkeypatch.setattr(addon, "get_database", lambda: db)

    addon.browse_movies(1, "plugin://plugin.video.bdix/")

    db.close_all()

    assert len(captured_dir_items) == 1
    item = captured_dir_items[0]
    # Properties: anidb first (highest priority)
    assert item.properties.get("UniqueID.anidb") == "12345"
    assert item.properties.get("UniqueID.anilist") == "67890"
    assert item.properties.get("UniqueID.mal") == "11111"
    assert item.properties.get("UniqueID.tmdb") == "550"
    assert item.properties.get("UniqueID.tvdb") == "999"
    # infotag.setUniqueIDs called with anidb as primary (default_id)
    assert captured_uniqueids
    ids, default = captured_uniqueids[0]
    assert default == "anidb"
    assert ids.get("anidb") == "12345"

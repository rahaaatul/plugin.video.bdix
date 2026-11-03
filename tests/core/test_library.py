"""
TDD tests for resources/lib/core.library

Pure functions for Kodi library integration — no xbmc imports needed.
"""

from resources.lib.core.library import _parse_artwork, movie_to_item, select_source


def test_select_source_auto_highest_picks_best_quality():
    """auto_highest returns the highest-ranked source."""
    sources = [
        {"url": "http://a/720p.mkv", "quality": "720p", "rank": 2},
        {"url": "http://b/1080p.mkv", "quality": "1080p", "rank": 3},
        {"url": "http://c/480p.mkv", "quality": "480p", "rank": 1},
    ]
    url, source = select_source(sources, "auto_highest")
    assert url == "http://b/1080p.mkv"
    assert source["quality"] == "1080p"  # pyrefly: ignore[bad-index, unsupported-operation]


def test_select_source_auto_lowest_picks_worst_quality():
    """auto_lowest returns the lowest-ranked source."""
    sources = [
        {"url": "http://a/720p.mkv", "quality": "720p", "rank": 2},
        {"url": "http://b/1080p.mkv", "quality": "1080p", "rank": 3},
        {"url": "http://c/480p.mkv", "quality": "480p", "rank": 1},
    ]
    url, source = select_source(sources, "auto_lowest")
    assert url == "http://c/480p.mkv"
    assert source["quality"] == "480p"  # pyrefly: ignore[bad-index, unsupported-operation]


def test_select_source_ask_returns_none_and_first_source():
    """ask mode returns (None, sources) so UI can show a dialog."""
    sources = [
        {"url": "http://a/720p.mkv", "quality": "720p", "rank": 2},
    ]
    url, source = select_source(sources, "ask")
    assert url is None
    assert source == sources


def test_select_source_empty_returns_none():
    """Empty source list returns (None, None)."""
    url, source = select_source([], "auto_highest")
    assert url is None
    assert source is None


def test_select_source_single_returns_it():
    """Single source returns that source regardless of mode."""
    sources = [{"url": "http://only.mkv", "quality": "720p", "rank": 2}]
    url, _source = select_source(sources, "auto_lowest")
    assert url == "http://only.mkv"


def test_movie_to_item_basic():
    """movie_to_item returns a dict with ListItem properties."""
    movie = {
        "tmdb_id": 550,
        "title": "Fight Club",
        "year": 1999,
        "poster": "/poster.jpg",
        "plot": "A ticking-time-bomb insomniac...",
        "sources": [
            {"url": "http://a/fightclub.mkv", "quality": "720p", "rank": 2},
        ],
    }
    item = movie_to_item(movie)
    assert item["tmdb_id"] == 550
    assert item["title"] == "Fight Club"
    assert item["year"] == 1999
    assert item["plot"] == "A ticking-time-bomb insomniac..."
    assert item["is_playable"] is True
    assert item["source_url"] == "http://a/fightclub.mkv"


def test_movie_to_item_no_sources():
    """Movie with no sources has source_url=None."""
    movie = {
        "tmdb_id": 1,
        "title": "No Source Movie",
        "year": 2000,
        "poster": None,
        "plot": "",
        "sources": [],
    }
    item = movie_to_item(movie)
    assert item["source_url"] is None
    assert item["is_playable"] is False


def test_movie_to_item_missing_poster():
    """Missing poster defaults to empty string."""
    movie = {
        "tmdb_id": 2,
        "title": "Test",
        "year": 2001,
        "poster": None,
        "plot": "",
        "sources": [],
    }
    item = movie_to_item(movie)
    assert item["poster"] == ""


def test_parse_artwork_from_database_record():
    """_parse_artwork extracts Kodi art keys from a database record."""
    item = {
        "poster_url": "http://example.com/poster.jpg",
        "backdrop_url": "http://example.com/fanart.jpg",
        "artwork": '{"clearlogo": [{"url": "http://example.com/logo.png"}], '
                   '"keyart": [{"url": "http://example.com/keyart.png"}], '
                   '"set.poster": [{"url": "http://example.com/setposter.png"}], '
                   '"set.fanart": [{"url": "http://example.com/setfanart.png"}]}',
    }
    art = _parse_artwork(item)
    assert art["poster"] == "http://example.com/poster.jpg"
    assert art["thumb"] == "http://example.com/poster.jpg"
    assert art["fanart"] == "http://example.com/fanart.jpg"
    assert art["clearlogo"] == "http://example.com/logo.png"
    assert art["keyart"] == "http://example.com/keyart.png"
    assert art["set.poster"] == "http://example.com/setposter.png"
    assert art["set.fanart"] == "http://example.com/setfanart.png"


def test_parse_artwork_empty():
    """_parse_artwork with empty item returns empty dict."""
    assert _parse_artwork({}) == {}

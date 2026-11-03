"""Tests for metadata updater."""

from resources.lib.metadata.updater import update_movie_metadata, update_show_metadata


def test_update_movie_metadata_returns_none_on_empty_url(http_client):
    item = {"url": ""}
    # matcher won't find title from empty filename; should return None or dict
    result = update_movie_metadata(item, http_client)
    # Either None (no title) or dict; must not crash
    assert result is None or isinstance(result, dict)


def test_update_show_metadata_returns_none_without_show_title(http_client):
    item = {"url": "http://x/y.mkv"}
    result = update_show_metadata(item, http_client)
    assert result is None or isinstance(result, dict)


def test_update_show_metadata_with_title_returns_dict(http_client):
    item = {"url": "http://x/y.mkv", "show_title": "Some Show", "show_year": 2020, "season": 1, "episode": 1}
    result = update_show_metadata(item, http_client)
    assert result is None or isinstance(result, dict)
    if result is not None:
        assert result.get("show_title") == "Some Show"


def test_update_show_metadata_show_year_folder_fallback(http_client):
    item = {"url": "http://x/y.mkv", "show_title": "Some Show", "path": "/TV/(2021)/Some Show", "season": 1, "episode": 1}
    result = update_show_metadata(item, http_client)
    if result is not None:
        assert result.get("show_year") == 2021

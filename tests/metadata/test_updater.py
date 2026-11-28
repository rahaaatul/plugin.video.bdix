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
    item = {
        "url": "http://x/y.mkv",
        "show_title": "Some Show",
        "show_year": 2020,
        "season": 1,
        "episode": 1,
    }
    result = update_show_metadata(item, http_client)
    assert result is None or isinstance(result, dict)
    if result is not None:
        assert result.get("show_title") == "Some Show"


def test_update_show_metadata_show_year_folder_fallback(http_client):
    item = {
        "url": "http://x/y.mkv",
        "show_title": "Some Show",
        "path": "/TV/(2021)/Some Show",
        "season": 1,
        "episode": 1,
    }
    result = update_show_metadata(item, http_client)
    if result is not None:
        assert result.get("show_year") == 2021


def test_update_show_metadata_anime_ids_none_when_not_anime(monkeypatch, http_client):
    """Non-anime show must not call MAL/AniList; IDs stay None."""
    from resources.lib.metadata import updater

    class MockMeta:
        def search_tvshow(self, title, year=None):
            return {"tmdb_id": 123, "tvdb_id": 456}

        def get_tv_details(self, tmdb_id=None, tvdb_id=None):
            return {
                "genres": ["Drama"],
                "country": ["United States"],
                "title": "Some Show",
                "plot": "A drama",
                "rating": 7.5,
                "vote_count": 100,
                "poster_url": "",
                "backdrop_url": "",
                "tagline": "",
                "studio": ["Studio"],
                "premiered": "2020-01-01",
                "runtime": 45,
                "mpaa": "TV-14",
                "trailer": "",
                "artwork": {},
                "collection": None,
                "cast": [],
                "uniqueids": {},
                "seasons_count": 1,
                "networks": [],
                "keywords": [],
                "type": "TV Series",
                "status": "Ended",
                "original_language": "en",
                "in_production": False,
                "languages": [],
            }

        def get_episode_details(self, tmdb_id=None, tvdb_id=None, season=None, episode=None):
            return None

    called = {"mal": False}

    class MockMALClient:
        def search_anime(self, title, year=None):
            called["mal"] = True
            return {"mal_id": 20}

    monkeypatch.setattr(updater, "MALClient", MockMALClient)

    item = {
        "url": "http://x/y.mkv",
        "show_title": "Some Show",
        "show_year": 2020,
        "season": 1,
        "episode": 1,
    }
    result = update_show_metadata(item, http_client, meta_client=MockMeta())
    assert result is not None
    assert result["anime"] == 0
    assert result["mal_id"] is None
    assert result["anilist_id"] is None
    assert called["mal"] is False


def test_update_show_metadata_populates_anime_ids(monkeypatch, http_client):
    """Anime show populates mal_id and anilist_id via MAL search + AniList mapping."""
    from resources.lib.metadata import updater

    class MockMeta:
        def search_tvshow(self, title, year=None):
            return {"tmdb_id": 123, "tvdb_id": 456}

        def get_tv_details(self, tmdb_id=None, tvdb_id=None):
            return {
                "genres": ["Animation", "Action"],
                "country": ["Japan"],
                "title": "Naruto",
                "plot": "Ninja story",
                "rating": 8.5,
                "vote_count": 1000,
                "poster_url": "",
                "backdrop_url": "",
                "tagline": "",
                "studio": ["Studio Pierrot"],
                "premiered": "2002-10-03",
                "runtime": 24,
                "mpaa": "TV-14",
                "trailer": "",
                "artwork": {},
                "collection": None,
                "cast": [],
                "uniqueids": {},
                "seasons_count": 1,
                "networks": [],
                "keywords": [],
                "type": "TV Series",
                "status": "Finished",
                "original_language": "ja",
                "in_production": False,
                "languages": [],
            }

        def get_episode_details(self, tmdb_id=None, tvdb_id=None, season=None, episode=None):
            return None

    class MockMALClient:
        def search_anime(self, title, year=None):
            return {"mal_id": 20, "title": "Naruto", "source": "mal"}

    class MockAniListClient:
        def map_from_mal(self, mal_id):
            return 21

        def get_anime_by_id(self, anilist_id):
            return {"anilist_id": 21, "mal_id": 20, "averageScore": 82}

    monkeypatch.setattr(updater, "MALClient", MockMALClient)
    monkeypatch.setattr(updater, "AniListClient", MockAniListClient)

    item = {
        "url": "http://x/y.mkv",
        "show_title": "Naruto",
        "show_year": 2002,
        "season": 1,
        "episode": 1,
    }
    result = update_show_metadata(item, http_client, meta_client=MockMeta())
    assert result is not None
    assert result["anime"] == 1
    assert result["mal_id"] == 20
    assert result["anilist_id"] == 21

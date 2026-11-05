"""
TDD tests for resources.lib.metadata.anilist — AniListClient + MALClient.

Uses FakeHttpClient to avoid real network calls.
"""

from resources.lib.metadata.anilist import AniListClient, MALClient


def test_mal_client_search_anime_returns_none_when_no_results(http_client):
    http_client.responses = {
        "https://api.jikan.moe/v4/anime?q=naruto": (True, '{"data": []}', None),
    }
    client = MALClient(http_client=http_client)
    result = client.search_anime("naruto")
    assert result is None


def test_mal_client_search_anime_returns_mal_id(http_client):
    http_client.responses = {
        "https://api.jikan.moe/v4/anime?q=naruto&sfw=True": (
            True,
            '{"data": [{"mal_id": 20, "title": "Naruto", "synopsis": "Ninja boy", '
            '"score": 8.2, "genres": [{"name": "Action"}], "studios": [{"name": "Pierrot"}], '
            '"aired": {"from": "2002-10-03"}, "episodes": 220, "status": "Finished Airing", '
            '"rating": "PG-13"}]}',
            None,
        ),
    }
    client = MALClient(http_client=http_client)
    result = client.search_anime("naruto")
    assert result is not None
    assert result["mal_id"] == 20
    assert result["title"] == "Naruto"
    assert result["source"] == "mal"


def test_mal_client_search_anime_with_year(http_client):
    http_client.responses = {
        "https://api.jikan.moe/v4/anime?q=naruto&sfw=True&year=2002": (
            True,
            '{"data": [{"mal_id": 20, "title": "Naruto"}]}',
            None,
        ),
    }
    client = MALClient(http_client=http_client)
    result = client.search_anime("naruto", year=2002)
    assert result is not None
    assert result["mal_id"] == 20


def test_mal_client_get_anime_by_id_returns_none_when_not_found(http_client):
    http_client.responses = {
        "https://api.jikan.moe/v4/anime/999999": (True, '{"data": {}}', None),
    }
    client = MALClient(http_client=http_client)
    result = client.get_anime_by_id(999999)
    assert result is None or result == {}


def test_anilist_map_from_mal_returns_none_on_invalid(http_client):
    http_client.responses = {
        "https://graphql.anilist.co": (
            True,
            '{"data": {"Media": null}}',
            None,
        ),
    }
    client = AniListClient(http_client=http_client)
    result = client.map_from_mal(999999999)
    assert result is None


def test_anilist_map_from_mal_returns_anilist_id(http_client):
    http_client.responses = {
        "https://graphql.anilist.co": (
            True,
            '{"data": {"Media": {"id": 21, "idMal": 20}}}',
            None,
        ),
    }
    client = AniListClient(http_client=http_client)
    result = client.map_from_mal(20)
    assert result == 21


def test_anilist_map_to_mal_returns_none_on_invalid(http_client):
    http_client.responses = {
        "https://graphql.anilist.co": (
            True,
            '{"data": {"Media": null}}',
            None,
        ),
    }
    client = AniListClient(http_client=http_client)
    result = client.map_to_mal(999999999)
    assert result is None


def test_anilist_map_to_mal_returns_mal_id(http_client):
    http_client.responses = {
        "https://graphql.anilist.co": (
            True,
            '{"data": {"Media": {"id": 21, "idMal": 20}}}',
            None,
        ),
    }
    client = AniListClient(http_client=http_client)
    result = client.map_to_mal(21)
    assert result == 20


def test_anilist_get_anime_by_id_returns_none_on_invalid(http_client):
    http_client.responses = {
        "https://graphql.anilist.co": (
            True,
            '{"data": {"Media": null}}',
            None,
        ),
    }
    client = AniListClient(http_client=http_client)
    result = client.get_anime_by_id(999999999)
    assert result is None


def test_anilist_get_anime_by_id_returns_metadata(http_client):
    http_client.responses = {
        "https://graphql.anilist.co": (
            True,
            '{"data": {"Media": {"id": 21, "idMal": 20, "title": {"romaji": "Naruto", '
            '"english": "Naruto", "native": ""}, "averageScore": 82, "meanScore": 80, '
            '"genres": ["Action", "Adventure"], "studios": {"edges": [{"node": {"name": "Pierrot"}}]}, '
            '"episodes": 220, "duration": 24, "status": "FINISHED", "season": "FALL", '
            '"seasonYear": 2002, "source": "MANGA", "countryOfOrigin": "JP", '
            '"coverImage": {"large": "http://cover.jpg"}, "bannerImage": "http://banner.jpg", '
            '"trailer": {"site": "youtube", "id": "abc123"}, "synopsis": "Ninja boy story", '
            '"tags": [{"name": "Ninja"}, {"name": "Shonen"}], "externalLinks": [], '
            '"nextAiringEpisode": null}}}',
            None,
        ),
    }
    client = AniListClient(http_client=http_client)
    result = client.get_anime_by_id(21)
    assert result is not None
    assert result["anilist_id"] == 21
    assert result["mal_id"] == 20
    assert result["title"]["romaji"] == "Naruto"
    assert result["averageScore"] == 82
    assert result["genres"] == ["Action", "Adventure"]
    assert result["countryOfOrigin"] == "JP"

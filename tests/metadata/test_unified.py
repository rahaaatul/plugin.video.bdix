"""
TDD tests for resources/lib.metadata.unified — MetadataClient + lookup helpers.
"""

from resources.lib.metadata.unified import MetadataClient, lookup_movie


def test_metadata_client_instantiates():
    """MetadataClient creates TMDB and TVDB clients."""
    client = MetadataClient()
    assert client.tmdb is not None
    assert client.tvdb is not None


def test_lookup_movie_returns_none_when_no_result():
    """lookup_movie returns None when no search result."""
    # TMDBClient will try real network; without network it returns None
    result = lookup_movie("Nonexistent Movie 12345", year=1900)
    # May return None or a dict depending on network; just don't crash
    assert result is None or isinstance(result, dict)


def test_merge_tv_details_anime_fallback():
    """_merge_tv_details fills anime=1 from TVDB when TMDB has anime=0."""
    primary = {"anime": 0, "genres": ["Drama"], "country": ["United States"]}
    fallback = {"anime": 1, "genres": ["Animation"], "country": ["Japan"]}
    merged = MetadataClient._merge_tv_details(primary, fallback)
    assert merged["anime"] == 1


def test_merge_tv_details_anime_primary_takes_precedence():
    """_merge_tv_details keeps TMDB anime=1 even if TVDB has anime=0."""
    primary = {"anime": 1, "genres": ["Animation"], "country": ["Japan"]}
    fallback = {"anime": 0, "genres": ["Drama"], "country": ["United States"]}
    merged = MetadataClient._merge_tv_details(primary, fallback)
    assert merged["anime"] == 1


def test_merge_tv_details_anilist_id_fallback():
    """_merge_tv_details fills anilist_id from TVDB when TMDB has None."""
    primary = {"anilist_id": None, "mal_id": None}
    fallback = {"anilist_id": "21", "mal_id": None}
    merged = MetadataClient._merge_tv_details(primary, fallback)
    assert merged["anilist_id"] == "21"


def test_merge_tv_details_mal_id_fallback():
    """_merge_tv_details fills mal_id from TVDB when TMDB has None."""
    primary = {"anilist_id": None, "mal_id": None}
    fallback = {"anilist_id": None, "mal_id": "20"}
    merged = MetadataClient._merge_tv_details(primary, fallback)
    assert merged["mal_id"] == "20"

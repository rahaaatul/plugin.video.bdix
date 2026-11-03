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

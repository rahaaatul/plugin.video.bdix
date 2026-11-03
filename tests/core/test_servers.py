"""
TDD tests for resources/lib/core.servers — MOVIE_SERVERS single source of truth.
"""

from resources.lib.core.servers import MOVIE_SERVERS


def test_movie_servers_is_non_empty_list():
    """MOVIE_SERVERS is a non-empty list of URL strings."""
    assert isinstance(MOVIE_SERVERS, list)
    assert len(MOVIE_SERVERS) > 0
    for url in MOVIE_SERVERS:
        assert isinstance(url, str)
        assert url.startswith("http://")


def test_movie_servers_contains_dhaka_flix():
    """MOVIE_SERVERS contains the known DHAKA-FLIX server URLs."""
    assert any("DHAKA-FLIX-7" in url for url in MOVIE_SERVERS)
    assert any("DHAKA-FLIX-14" in url for url in MOVIE_SERVERS)

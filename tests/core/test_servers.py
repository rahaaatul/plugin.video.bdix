"""
TDD tests for resources/lib.core.servers — SERVERS single source of truth.
"""

from resources.lib.core.servers import SERVERS


def test_servers_is_non_empty_list():
    """SERVERS is a non-empty list of URL strings."""
    assert isinstance(SERVERS, list)
    assert len(SERVERS) > 0
    for url in SERVERS:
        assert isinstance(url, str)
        assert url.startswith("http://")


def test_servers_contains_dhaka_flix():
    """SERVERS contains the known DHAKA-FLIX server URLs."""
    assert any("DHAKA-FLIX-7" in url for url in SERVERS)
    assert any("DHAKA-FLIX-14" in url for url in SERVERS)

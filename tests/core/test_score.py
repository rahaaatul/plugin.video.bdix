"""
TDD tests for resources.lib.core.score — normalize_score() rating scale conversion.
"""

from resources.lib.core.score import normalize_score


def test_kodi_score_from_mal_10_scale():
    assert normalize_score(7.5, "10") == 8


def test_kodi_score_from_anilist_100_scale():
    assert normalize_score(75, "100") == 8


def test_kodi_score_boundary_zero_clamps_to_one():
    assert normalize_score(0, "100") == 1


def test_kodi_score_boundary_max_clamps_to_ten():
    assert normalize_score(100, "100") == 10


def test_kodi_score_tvdb_10000_scale():
    assert normalize_score(5571, "10000") == 6


def test_kodi_score_none_returns_none():
    assert normalize_score(None, "10") is None


def test_kodi_score_unknown_scale_defaults_to_10():
    assert normalize_score(5, "unknown") == 5


def test_kodi_score_5_scale():
    assert normalize_score(3, "5") == 6

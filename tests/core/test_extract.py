"""
TDD tests for resources/lib/core.extract — _extract_path_year.
"""

from resources.lib.core.extract import _extract_path_year


def test_extract_path_year_from_parens():
    """_extract_path_year extracts 4-digit year from '(1995)/movie.mkv'."""
    assert _extract_path_year("(1995)/movie.mkv") == 1995


def test_extract_path_year_from_range():
    """_extract_path_year extracts first year from '(1960-1994)/'."""
    assert _extract_path_year("(1960-1994)/") == 1960


def test_extract_path_year_none_when_no_year():
    """_extract_path_year returns None when no 4-digit year in parens."""
    assert _extract_path_year("random/path/movie.mkv") is None
    assert _extract_path_year("(abc)/movie.mkv") is None

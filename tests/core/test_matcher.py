"""
TDD tests for resources/lib/core/matcher.py

Filename → (title, year, confidence) extraction for TMDB matching.
"""

from resources.lib.core.matcher import match_filename


def test_dot_separated_title_with_year():
    """12.Angry.Men.1957.720p.mkv → title='12 Angry Men', year=1957."""
    title, year, conf = match_filename("12.Angry.Men.1957.720p.BluRay.x264.mkv")
    assert title == "12 Angry Men"
    assert year == 1957
    assert conf > 0.8


def test_parens_title_with_year():
    """12 Angry Men (1957) 720p.mkv → title='12 Angry Men', year=1957."""
    title, year, conf = match_filename("12 Angry Men (1957) 720p.mkv")
    assert title == "12 Angry Men"
    assert year == 1957
    assert conf > 0.8


def test_simple_title_year():
    """Citizen.Kane.1941.1080p.mkv → title='Citizen Kane', year=1941."""
    title, year, conf = match_filename("Citizen.Kane.1941.1080p.mkv")
    assert title == "Citizen Kane"
    assert year == 1941
    assert conf > 0.8


def test_no_year_returns_none():
    """Filename without a 4-digit year returns year=None, low confidence."""
    _title, year, conf = match_filename("Some Random Video.mkv")
    assert year is None
    assert conf < 0.5


def test_year_in_title_not_confused():
    """2001.A.Space.Odyssey.1968.1080p.mkv → year=1968, not 2001."""
    title, year, conf = match_filename("2001.A.Space.Odyssey.1968.1080p.mkv")
    assert title == "2001 A Space Odyssey"
    assert year == 1968
    assert conf > 0.8


def test_multiple_dots_cleaned_to_spaces():
    """The.Godfather.1972.720p.mkv → title='The Godfather'."""
    title, year, _conf = match_filename("The.Godfather.1972.720p.mkv")
    assert title == "The Godfather"
    assert year == 1972


def test_release_group_and_codec_ignored():
    """Title.Year.720p.BluRay.x264.Group.mkv → codec/release group stripped."""
    title, year, _conf = match_filename("Inception.2010.1080p.BluRay.x264.YIFY.mkv")
    assert title == "Inception"
    assert year == 2010


def test_underscore_separated():
    """Title_Year_Q.mkv → title='Title Year'."""
    title, year, _conf = match_filename("Pulp_Fiction_1994_720p.mkv")
    assert title == "Pulp Fiction"
    assert year == 1994


def test_path_year_fallback_when_filename_has_no_year():
    """Filename without year + path_year from folder → uses path year."""
    title, year, conf = match_filename("Some Movie.mkv", path_year=1995)
    assert title == "Some Movie"
    assert year == 1995
    assert conf == 0.6


def test_path_year_lower_confidence_than_filename_year():
    """Filename year wins over path year, with higher confidence."""
    title, year, conf = match_filename("Movie.2010.mkv", path_year=1995)
    assert title == "Movie"
    assert year == 2010
    assert conf == 0.9


def test_path_year_with_dot_separated_no_year():
    """Some.Movie.mkv + path_year=1999 → title='Some Movie', year=1999."""
    title, year, conf = match_filename("Some.Movie.mkv", path_year=1999)
    assert title == "Some Movie"
    assert year == 1999
    assert conf == 0.6


def test_path_year_with_underscore_no_year():
    """Some_Movie.mkv + path_year=2005 → title='Some Movie', year=2005."""
    title, year, conf = match_filename("Some_Movie.mkv", path_year=2005)
    assert title == "Some Movie"
    assert year == 2005
    assert conf == 0.6


def test_path_year_none_defaults_to_original_behavior():
    """path_year=None behaves exactly as before."""
    _title, year, conf = match_filename("No Year Here.mkv")
    assert year is None
    assert conf == 0.2

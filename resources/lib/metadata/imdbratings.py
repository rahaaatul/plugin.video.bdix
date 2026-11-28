# -*- coding: UTF-8 -*-
#
# Copyright (C) 2020, Team Kodi
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this add-on.  If not, see <https://www.gnu.org/licenses/>.
#
# IMDb ratings / Top 250 scraping, modelled after Kodi's
# metadata.themoviedb.org.python/lib/tmdbscraper/imdbratings.py.
#
import json
import re

IMDB_RATINGS_URL = "https://www.imdb.com/title/{}/"
IMDB_LDJSON_REGEX = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.DOTALL)
IMDB_TOP250_REGEX = re.compile(r"Top rated movie #(\d+)")

# Previous IMDb page design (before June 2021)
IMDB_RATING_REGEX_PREVIOUS = re.compile(r'itemprop="ratingValue".*?>.*?([\d.]+).*?<', re.DOTALL)
IMDB_VOTES_REGEX_PREVIOUS = re.compile(r'itemprop="ratingCount".*?>.*?([\d,]+).*?<', re.DOTALL)
IMDB_TOP250_REGEX_PREVIOUS = re.compile(r"Top Rated Movies #(\d+)")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/87.0.4280.88 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def get_details(uniqueids, http):
    """Fetch IMDb rating / votes / Top 250 rank for a title.

    ``uniqueids`` is a dict (e.g. TMDB ``uniqueids``) that may contain an
    ``imdb`` key. ``http`` is a BDIX ``HttpClient`` instance used to fetch the
    IMDb page HTML.  Returns a dict with optional ``top250`` (int) and/or
    ``ratings`` ({"imdb": {"rating": float, "votes": int}}).
    """
    imdb_id = None
    if isinstance(uniqueids, dict):
        imdb_id = uniqueids.get("imdb")
    if not imdb_id:
        return {}
    votes, rating, top250 = _get_ratinginfo(imdb_id, http)
    return _assemble_imdb_result(votes, rating, top250)


def _get_ratinginfo(imdb_id, http):
    ok, body, _error = http.get(IMDB_RATINGS_URL.format(imdb_id), headers=HEADERS, timeout=20)
    if not ok:
        return None, None, None
    return _parse_imdb_result(body)


def _assemble_imdb_result(votes, rating, top250):
    result = {}
    if top250:
        result["info"] = {"top250": top250}
    if votes and rating:
        result["ratings"] = {"imdb": {"rating": rating, "votes": votes}}
    return result


def _parse_imdb_result(input_html):
    rating, votes = _parse_imdb_rating_and_votes(input_html)
    if rating is None or votes is None:
        rating = _parse_imdb_rating_previous(input_html)
        votes = _parse_imdb_votes_previous(input_html)
    top250 = _parse_imdb_top250(input_html)
    if top250 is None:
        top250 = _parse_imdb_top250_previous(input_html)
    return votes, rating, top250


def _parse_imdb_rating_and_votes(input_html):
    match = re.search(IMDB_LDJSON_REGEX, input_html)
    if not match:
        return None, None
    try:
        ldjson = json.loads(match.group(1).replace("\n", ""))
    except (ValueError, TypeError):
        return None, None
    try:
        aggregate_rating = ldjson.get("aggregateRating", {})
        rating_value = aggregate_rating.get("ratingValue")
        rating_count = aggregate_rating.get("ratingCount")
        return rating_value, rating_count
    except AttributeError:
        return None, None


def _parse_imdb_top250(input_html):
    match = re.search(IMDB_TOP250_REGEX, input_html)
    if match:
        return int(match.group(1))
    return None


def _parse_imdb_rating_previous(input_html):
    match = re.search(IMDB_RATING_REGEX_PREVIOUS, input_html)
    if match:
        try:
            return float(match.group(1))
        except ValueError:
            return None
    return None


def _parse_imdb_votes_previous(input_html):
    match = re.search(IMDB_VOTES_REGEX_PREVIOUS, input_html)
    if match:
        try:
            return int(match.group(1).replace(",", ""))
        except ValueError:
            return None
    return None


def _parse_imdb_top250_previous(input_html):
    match = re.search(IMDB_TOP250_REGEX_PREVIOUS, input_html)
    if match:
        return int(match.group(1))
    return None

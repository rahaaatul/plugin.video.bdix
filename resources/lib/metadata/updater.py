"""Metadata updaters for movies and shows."""

import json

from resources.lib.core.extract import _extract_path_year
from resources.lib.core.matcher import match_filename
from resources.lib.metadata.tmdb import TMDBClient
from resources.lib.metadata.unified import MetadataClient

_MOVIE_CACHE = {}
_SHOW_CACHE = {}


def update_movie_metadata(item, http_client, tmdb_client=None, addon=None):
    """Return metadata dict for a movie item, or None if no title."""
    from urllib.parse import unquote, urlparse

    parsed = urlparse(item.get("url", ""))
    filename = unquote(parsed.path.rsplit("/", 1)[-1])
    path_year = item.get("year") or _extract_path_year(item.get("path", ""))
    title, year, _conf = match_filename(filename, path_year=path_year)

    # Resolve the active API key up front so the cache key can include it;
    # this invalidates cached entries instantly if a user updates their
    # tokens in the addon settings screen.
    if tmdb_client is not None and getattr(tmdb_client, "api_key", None):
        _api_key = tmdb_client.api_key
    else:
        from resources.lib.core.settings import get_tmdb_api_key

        _api_key = get_tmdb_api_key(addon)

    if title:
        cache_key = (title, year, hash(_api_key))
        if cache_key in _MOVIE_CACHE:
            return _MOVIE_CACHE[cache_key]
    if tmdb_client is None:
        tmdb = TMDBClient(addon=addon)
    else:
        tmdb = tmdb_client

    if not title:
        return None
    if not year and path_year:
        year = path_year

    real_tmdb_id = None
    poster_url = ""
    backdrop_url = ""
    plot = ""
    tagline = ""
    rating = None
    vote_count = None
    genres = None
    studio = None
    country = None
    runtime = None
    premiered = None
    cast = None
    uniqueids = None
    mpaa = None
    trailer = None
    artwork = None
    collection = None

    try:
        search = tmdb.search_movie(title, year=year)
        if search:
            real_tmdb_id = int(search["id"])
            details = tmdb.get_movie_details(real_tmdb_id)
            if details:
                poster_url = details.get("poster_url", "") or ""
                backdrop_url = details.get("backdrop_url", "") or ""
                plot = details.get("plot", "") or ""
                tagline = details.get("tagline", "") or ""
                rating = details.get("rating")
                vote_count = details.get("vote_count")
                genres = ", ".join(details.get("genres", []))
                studio = ", ".join(details.get("studio", []))
                country = ", ".join(details.get("country", []))
                runtime = details.get("runtime")
                premiered = details.get("premiered")
                mpaa = details.get("mpaa") or ""
                trailer = details.get("trailer") or ""
                artwork = (
                    json.dumps(details.get("artwork", {}))
                    if details.get("artwork")
                    else None
                )
                collection = (
                    json.dumps(details.get("collection", {}))
                    if details.get("collection")
                    else None
                )
                cast = (
                    json.dumps(details.get("cast", []))
                    if details.get("cast")
                    else None
                )
                uniqueids = (
                    json.dumps(details.get("uniqueids", {}))
                    if details.get("uniqueids")
                    else None
                )
    except Exception:
        pass

    pseudo_tmdb = None
    try:
        from resources.lib.core.settings import pseudo_id

        pseudo_tmdb = pseudo_id(item.get("url", ""))
    except Exception:
        pseudo_tmdb = None
    store_tmdb_id = real_tmdb_id if real_tmdb_id else pseudo_tmdb

    _result = {
        "title": title,
        "year": year,
        "tmdb_id": store_tmdb_id,
        "poster_url": poster_url,
        "backdrop_url": backdrop_url,
        "plot": plot,
        "tagline": tagline,
        "rating": rating,
        "vote_count": vote_count,
        "genres": genres,
        "studio": studio,
        "country": country,
        "runtime": runtime,
        "premiered": premiered,
        "mpaa": mpaa,
        "trailer": trailer,
        "artwork": artwork,
        "collection": collection,
        "cast": cast,
        "uniqueids": uniqueids,
    }
    if title:
        _MOVIE_CACHE[cache_key] = _result
    return _result


def update_show_metadata(item, http_client, meta_client=None, addon=None):
    """Return metadata dict for a show item, or None."""
    if meta_client is None:
        meta = MetadataClient(addon=addon)
    else:
        meta = meta_client
    show_title = item.get("show_title", "")
    show_year = item.get("show_year")
    if show_year is None:
        show_year = _extract_path_year(item.get("path", ""))
    if not show_title:
        return None

    real_tvdb_id = None
    real_tmdb_id = None
    show_details = None
    try:
        search = meta.search_tvshow(show_title, year=show_year)
        if search:
            real_tvdb_id = int(search["id"])
            real_tmdb_id = search.get("tmdb_id")
            show_details = meta.get_tv_details(real_tvdb_id)
    except Exception:
        pass

    season = item.get("season")
    episode = item.get("episode")

    ep_poster_url = ""
    ep_plot = ""
    ep_title = ""
    ep_rating = None
    ep_vote_count = None
    ep_air_date = None
    ep_uniqueids = None

    if real_tvdb_id is not None and season is not None and episode is not None:
        try:
            ep_details = meta.get_episode_details(real_tvdb_id, season, episode)
            if ep_details:
                ep_poster_url = ep_details.get("poster_url", "") or ""
                ep_plot = ep_details.get("plot", "") or ""
                ep_title = ep_details.get("title", "") or ""
                ep_rating = ep_details.get("rating")
                ep_vote_count = ep_details.get("vote_count")
                ep_air_date = ep_details.get("air_date")
                ep_uniqueids = (
                    json.dumps(ep_details.get("uniqueids", {}))
                    if ep_details.get("uniqueids")
                    else None
                )
        except Exception:
            pass

    return {
        "show_title": show_title,
        "show_year": show_year,
        "season": season,
        "episode": episode,
        "tvdb_id": real_tvdb_id,
        "tmdb_id": real_tmdb_id,
        "show_details": show_details,
        "ep_title": ep_title,
        "ep_plot": ep_plot,
        "ep_rating": ep_rating,
        "ep_vote_count": ep_vote_count,
        "ep_air_date": ep_air_date,
        "ep_poster_url": ep_poster_url,
        "ep_uniqueids": ep_uniqueids,
    }

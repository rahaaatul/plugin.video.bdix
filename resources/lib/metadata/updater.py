"""Metadata updaters for movies and shows."""

try:
    import requests
except ImportError:  # pragma: no cover - Kodi provides script.module.requests
    requests = None

import json
import os
from concurrent.futures import ThreadPoolExecutor

try:
    import xbmc
except ImportError:  # pragma: no cover - only outside Kodi
    xbmc = None

from resources.lib.core.extract import _extract_path_year
from resources.lib.core.matcher import match_filename
from resources.lib.core.telemetry import log, log_exception
from resources.lib.metadata.anilist import AniListClient, MALClient
from resources.lib.metadata.imdbratings import get_details as _imdb_get_details
from resources.lib.metadata.tmdb import TMDBClient
from resources.lib.metadata.tvdb import TVDBClient
from resources.lib.metadata.unified import MetadataClient

_MOVIE_CACHE = {}
_SHOW_CACHE = {}


def is_anime(genres, countries):
    """Detect anime from genre list and country list.

    Anime heuristic: genre contains "Animation"/"Anime" AND
    origin country contains "JP"/"Japan".
    """
    if not genres and not countries:
        return False

    genre_text = ""
    if isinstance(genres, list):
        genre_text = ", ".join(str(g) for g in genres)
    elif isinstance(genres, str):
        genre_text = genres

    country_text = ""
    if isinstance(countries, list):
        country_text = ", ".join(str(c) for c in countries)
    elif isinstance(countries, str):
        country_text = countries

    combined = (genre_text + " " + country_text).lower()

    has_animation = any(k in combined for k in ("animation", "anime"))
    has_japan = any(k in combined for k in ("jp", "japan"))

    return has_animation and has_japan


def _tmdb_rating(details):
    rating = details.get("rating")
    if rating is None:
        return None
    try:
        return (float(rating), int(details.get("vote_count") or 0))
    except (ValueError, TypeError):
        return None


TRAKT_CLIENT_ID = "5f2dc73b6b11c2ac212f5d8b4ec8f3dc4b727bb3f026cd254d89eda997fe64ae"


def _fetch_trakt_rating(tmdb_id, mediatype):
    if not tmdb_id:
        return None
    import requests

    try:
        path = "movie" if mediatype == "movie" else "show"
        r = requests.get(
            f"https://api.trakt.tv/{path}s/{tmdb_id}",
            headers={
                "Content-Type": "application/json",
                "trakt-api-version": "2",
                "trakt-api-key": TRAKT_CLIENT_ID,
            },
            timeout=15,
        )
        if r.status_code != 200:
            return None
        data = r.json()
        rating = data.get("rating")
        votes = data.get("votes", 0)
        if rating is None:
            return None
        return (float(rating), int(votes or 0))
    except Exception:
        return None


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

    cache_key = None
    if title:
        cache_key = (title, year, hash(_api_key))
        if cache_key in _MOVIE_CACHE:
            return _MOVIE_CACHE[cache_key]
    if not title:
        return None
    if not year and path_year:
        year = path_year

    tmdb_id = None
    tvdb_id = None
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
    writers = None
    directors = None
    uniqueids = None
    mpaa = None
    trailer = None
    artwork = None
    collection = None
    top250 = None

    tmdb_details = {}
    tvdb_search = {}
    _anime = False

    def _fetch_tmdb():
        nonlocal tmdb_id, tmdb_details
        try:
            tmdb = tmdb_client if tmdb_client is not None else TMDBClient(addon=addon)
            search = tmdb.search_movie(title, year=year)
            if search:
                tmdb_id = int(search["id"])
                details = tmdb.get_movie_details(tmdb_id)
                if details:
                    tmdb_details = details
        except (requests.RequestException, json.JSONDecodeError, KeyError, TypeError) as exc:
            log_exception("updater._fetch_tmdb", exc, level=xbmc.LOGWARNING)

    def _fetch_tvdb():
        nonlocal tvdb_id, tvdb_search
        try:
            tvdb = TVDBClient(addon=addon)
            search = tvdb.search_movie(title, year=year)
            if search:
                tvdb_search = search
                # TVDB v4 search results carry the id as "id" (or "tvdb_id" on some
                # responses); normalise both so we actually persist the tvdb id.
                raw_id = search.get("tvdb_id")
                if raw_id is None:
                    raw_id = search.get("id")
                if raw_id is not None:
                    try:
                        tvdb_id = int(str(raw_id).replace("series-", ""))
                    except (ValueError, TypeError):
                        tvdb_id = None
        except (requests.RequestException, json.JSONDecodeError, KeyError, TypeError) as exc:
            log_exception("updater._fetch_tvdb", exc, level=xbmc.LOGWARNING)

    # Run TMDB and TVDB lookups in parallel for the same movie file
    with ThreadPoolExecutor(max_workers=2) as executor:
        tmdb_future = executor.submit(_fetch_tmdb)
        tvdb_future = executor.submit(_fetch_tvdb)
        tmdb_future.result()
        tvdb_future.result()

    # Fallback: when neither TMDB nor TVDB matched the filename-derived title,
    # retry once using the parent folder name, which is often cleaner
    # (e.g. folder "Cursa (2025) ..." vs weird file "The Race a.k.a Cursa ...").
    if tmdb_id is None and tvdb_id is None:
        folder_name = os.path.basename(os.path.dirname(item.get("path", "")))
        if folder_name:
            folder_title, folder_year, _folder_conf = match_filename(folder_name, path_year=year)
            if folder_title:
                log(
                    "BDIX metadata: filename match failed for {}, retrying with "
                    "folder title {} (year {})".format(
                        item.get("path"), folder_title, folder_year or year
                    ),
                    xbmc.LOGDEBUG,
                )
                _f_tmdb_id = None
                _f_tvdb_id = None
                _f_tmdb_details = {}
                _f_tvdb_search = {}

                def _fetch_tmdb_folder():
                    nonlocal _f_tmdb_id, _f_tmdb_details
                    try:
                        tmdb = tmdb_client if tmdb_client is not None else TMDBClient(addon=addon)
                        search = tmdb.search_movie(folder_title, year=folder_year or year)
                        if search:
                            _f_tmdb_id = int(search["id"])
                            details = tmdb.get_movie_details(_f_tmdb_id)
                            if details:
                                _f_tmdb_details = details
                    except (
                        requests.RequestException,
                        json.JSONDecodeError,
                        KeyError,
                        TypeError,
                    ) as exc:
                        log_exception("updater._fetch_tmdb_folder", exc, level=xbmc.LOGWARNING)

                def _fetch_tvdb_folder():
                    nonlocal _f_tvdb_id, _f_tvdb_search
                    try:
                        tvdb = TVDBClient(addon=addon)
                        search = tvdb.search_movie(folder_title, year=folder_year or year)
                        if search:
                            _f_tvdb_search = search
                            raw_id = search.get("tvdb_id")
                            if raw_id is None:
                                raw_id = search.get("id")
                            if raw_id is not None:
                                try:
                                    _f_tvdb_id = int(str(raw_id).replace("series-", ""))
                                except (ValueError, TypeError):
                                    _f_tvdb_id = None
                    except (
                        requests.RequestException,
                        json.JSONDecodeError,
                        KeyError,
                        TypeError,
                    ) as exc:
                        log_exception("updater._fetch_tvdb_folder", exc, level=xbmc.LOGWARNING)

                with ThreadPoolExecutor(max_workers=2) as executor:
                    tf = executor.submit(_fetch_tmdb_folder)
                    vf = executor.submit(_fetch_tvdb_folder)
                    tf.result()
                    vf.result()

                if _f_tmdb_id is not None:
                    tmdb_id = _f_tmdb_id
                    tmdb_details = _f_tmdb_details
                if _f_tvdb_id is not None:
                    tvdb_id = _f_tvdb_id
                    tvdb_search = _f_tvdb_search

    # IMDb Top 250 rank + rating/votes via IMDb page scraping (like the Kodi TMDB addon)
    _imdb_top250 = None
    _imdb_scraped_rating = None
    _imdb_scraped_votes = None
    if tmdb_details.get("uniqueids"):
        try:
            _imdb_info = _imdb_get_details(tmdb_details.get("uniqueids"), http_client)
            _imdb_top250 = (_imdb_info.get("info") or {}).get("top250")
            _imdb_scraped = (_imdb_info.get("ratings") or {}).get("imdb", {})
            _imdb_scraped_rating = _imdb_scraped.get("rating")
            _imdb_scraped_votes = _imdb_scraped.get("votes")
        except (
            requests.RequestException,
            json.JSONDecodeError,
            KeyError,
            TypeError,
            ValueError,
        ) as exc:
            log_exception("updater.update_movie_metadata.imdb", exc, level=xbmc.LOGWARNING)

    # TMDB is primary; TVDB fills in any field TMDB did not provide
    poster_url = tmdb_details.get("poster_url") or ""
    backdrop_url = tmdb_details.get("backdrop_url") or ""
    plot = tmdb_details.get("plot") or ""
    tagline = tmdb_details.get("tagline") or ""
    rating = tmdb_details.get("rating")
    vote_count = tmdb_details.get("vote_count")
    tmdb_genres = tmdb_details.get("genres", [])
    tmdb_country = tmdb_details.get("country", [])
    genres = ", ".join(tmdb_genres) if tmdb_genres else None
    studio_list = tmdb_details.get("studio", []) or []
    if addon is not None:
        try:
            if addon.getSetting("add_multiple_studios") != "true" and studio_list:
                studio_list = studio_list[:1]
        except Exception:
            pass
    studio = ", ".join(studio_list) if studio_list else None
    country = ", ".join(tmdb_country) if tmdb_country else None
    runtime = tmdb_details.get("runtime")
    premiered = tmdb_details.get("premiered")
    mpaa = tmdb_details.get("mpaa") or ""
    trailer = tmdb_details.get("trailer") or ""
    artwork = json.dumps(tmdb_details.get("artwork", {})) if tmdb_details.get("artwork") else None
    collection = (
        json.dumps(tmdb_details.get("collection", {})) if tmdb_details.get("collection") else None
    )
    _tmdb_rating_tuple = _tmdb_rating(tmdb_details)
    _trakt_rating = (
        _fetch_trakt_rating(tmdb_details.get("id"), "movie") if tmdb_details.get("id") else None
    )
    _ratings = {}
    if _tmdb_rating_tuple:
        _ratings["themoviedb"] = _tmdb_rating_tuple
    if _imdb_scraped_rating and _imdb_scraped_votes:
        _ratings["imdb"] = (_imdb_scraped_rating, _imdb_scraped_votes)
    if _trakt_rating:
        _ratings["trakt"] = _trakt_rating
    ratings = json.dumps({k: list(v) for k, v in _ratings.items()}) if _ratings else None
    cast = json.dumps(tmdb_details.get("cast", [])) if tmdb_details.get("cast") else None
    writers = ", ".join(tmdb_details.get("writers", [])) if tmdb_details.get("writers") else None
    directors = (
        ", ".join(tmdb_details.get("directors", [])) if tmdb_details.get("directors") else None
    )
    tags = ", ".join(tmdb_details.get("tags", [])) if tmdb_details.get("tags") else None
    if addon is not None:
        try:
            if addon.getSetting("add_keywords_as_tags") != "true":
                tags = None
        except Exception:
            pass
    uniqueids = (
        json.dumps(tmdb_details.get("uniqueids", {})) if tmdb_details.get("uniqueids") else None
    )
    top250 = int(_imdb_top250) if _imdb_top250 else None
    budget = tmdb_details.get("budget")
    revenue = tmdb_details.get("revenue")
    popularity = tmdb_details.get("popularity")
    original_language = tmdb_details.get("original_language")
    spoken_languages = (
        ", ".join(
            lang.get("iso_639_1", "") for lang in (tmdb_details.get("spoken_languages") or [])
        )
        or None
    )
    status = tmdb_details.get("status")
    homepage = tmdb_details.get("homepage")

    # TVDB fallback for fields TMDB did not return
    if not poster_url and tvdb_search.get("image_url"):
        poster_url = tvdb_search["image_url"]
    if not plot and tvdb_search.get("overview"):
        plot = tvdb_search["overview"]
    if not genres and tvdb_search.get("genres"):
        genres = ", ".join(tvdb_search["genres"])
    if not studio and tvdb_search.get("studios"):
        studio_list = tvdb_search["studios"]
        if addon is not None:
            try:
                if addon.getSetting("add_multiple_studios") != "true" and studio_list:
                    studio_list = studio_list[:1]
            except Exception:
                pass
        studio = ", ".join(studio_list) if studio_list else None
    if not year and tvdb_search.get("year"):
        try:
            year = int(tvdb_search["year"])
        except (ValueError, TypeError):
            year = tvdb_search["year"]
    if not title and tvdb_search.get("name"):
        title = tvdb_search["name"]

    # Anime detection: genre contains Animation/Anime AND country contains JP/Japan
    anime_genres = (
        tmdb_genres
        if tmdb_genres
        else (tvdb_search.get("genres", []) if isinstance(tvdb_search.get("genres"), list) else [])
    )
    anime_countries = (
        tmdb_country
        if tmdb_country
        else ([tvdb_search.get("country")] if tvdb_search.get("country") else [])
    )
    _anime = is_anime(anime_genres, anime_countries)
    if _anime and genres and "Anime" not in genres:
        genres = genres + ", Anime"
    elif _anime and not genres:
        genres = "Anime"

    # MAL canonical search -> AniList ID mapping (anime only)
    mal_id = None
    anilist_id = None
    if _anime:
        try:
            mal_client = MALClient()
            anilist_client = AniListClient()
            mal_result = mal_client.search_anime(title, year=year)
            if mal_result:
                mal_id = mal_result.get("mal_id")
                if mal_id:
                    anilist_id = anilist_client.map_from_mal(mal_id)
                    if anilist_id:
                        anilist_details = anilist_client.get_anime_by_id(anilist_id)
                        if anilist_details:
                            if not genres and anilist_details.get("genres"):
                                genres = ", ".join(anilist_details["genres"])
                            if not studio and anilist_details.get("studios"):
                                studio_list = anilist_details["studios"]
                                if addon is not None:
                                    try:
                                        if (
                                            addon.getSetting("add_multiple_studios") != "true"
                                            and studio_list
                                        ):
                                            studio_list = studio_list[:1]
                                    except Exception:
                                        pass
                                studio = ", ".join(studio_list) if studio_list else None
                            if not country and anilist_details.get("countryOfOrigin"):
                                country = anilist_details["countryOfOrigin"]
        except (requests.RequestException, json.JSONDecodeError, KeyError, TypeError) as exc:
            log_exception("updater.update_movie_metadata.anime", exc, level=xbmc.LOGWARNING)

    _result = {
        "title": title,
        "year": year,
        "tmdb_id": tmdb_id,
        "tvdb_id": tvdb_id,
        "anime": 1 if _anime else 0,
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
        "writers": writers,
        "directors": directors,
        "tags": tags,
        "ratings": ratings,
        "uniqueids": uniqueids,
        "top250": top250,
        "budget": budget,
        "revenue": revenue,
        "popularity": popularity,
        "original_language": original_language,
        "spoken_languages": spoken_languages,
        "status": status,
        "homepage": homepage,
        "anidb_id": None,
        "anilist_id": anilist_id,
        "mal_id": mal_id,
    }
    if title and cache_key is not None:
        _MOVIE_CACHE[cache_key] = _result
    return _result


def _is_show_anime(show_details):
    """Detect anime from TVDB show details dict."""
    if not show_details:
        return False
    return is_anime(show_details.get("genres", []), show_details.get("country", []))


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

    tvdb_id = None
    tmdb_id = None
    mal_id = None
    anilist_id = None
    show_details = None
    try:
        search = meta.search_tvshow(show_title, year=show_year)
        if search:
            # TMDB search returns id/tmdb_id directly; TVDB search returns
            # id as "series-NNNNN" plus a tvdb_id field.
            tmdb_id = search.get("tmdb_id")
            tvdb_id_raw = search.get("tvdb_id")
            if tvdb_id_raw is not None:
                try:
                    tvdb_id = int(tvdb_id_raw)
                except (ValueError, TypeError):
                    tvdb_id = None
            else:
                raw_id = search.get("id")
                if raw_id:
                    raw_str = str(raw_id)
                    if raw_str.startswith("series-"):
                        try:
                            tvdb_id = int(raw_str.replace("series-", ""))
                        except (ValueError, TypeError):
                            tvdb_id = None
                    elif tmdb_id is None:
                        try:
                            tvdb_id = int(raw_str)
                        except (ValueError, TypeError):
                            tvdb_id = None
            # TMDB find endpoint: map tvdb_id → tmdb_id when we only have tvdb_id
            if tvdb_id is not None and tmdb_id is None:
                try:
                    find_result = meta.find_tmdb_id(tvdb_id, external_source="tvdb_id")
                    if find_result:
                        tmdb_id = find_result.get("tmdb_id")
                except (
                    requests.RequestException,
                    json.JSONDecodeError,
                    KeyError,
                    TypeError,
                ) as exc:
                    log_exception(
                        "updater.update_show_metadata.find_tmdb_id", exc, level=xbmc.LOGWARNING
                    )
            if tmdb_id is not None or tvdb_id is not None:
                show_details = meta.get_tv_details(tmdb_id=tmdb_id, tvdb_id=tvdb_id)
                mal_id = None
                anilist_id = None
                if show_details and _is_show_anime(show_details):
                    sd_genres = show_details.get("genres", [])
                    if "Anime" not in sd_genres:
                        sd_genres.append("Anime")
                        show_details["genres"] = sd_genres
                    # MAL canonical search -> AniList ID mapping
                    try:
                        mal_client = MALClient()
                        anilist_client = AniListClient()
                        mal_result = mal_client.search_anime(show_title, year=show_year)
                        if mal_result:
                            mal_id = mal_result.get("mal_id")
                            if mal_id:
                                anilist_id = anilist_client.map_from_mal(mal_id)
                                if anilist_id:
                                    anilist_details = anilist_client.get_anime_by_id(anilist_id)
                                    if anilist_details:
                                        if not show_details.get("genres") and anilist_details.get(
                                            "genres"
                                        ):
                                            show_details["genres"] = anilist_details["genres"]
                                        if not show_details.get("studio") and anilist_details.get(
                                            "studios"
                                        ):
                                            show_details["studio"] = anilist_details["studios"]
                    except (
                        requests.RequestException,
                        json.JSONDecodeError,
                        KeyError,
                        TypeError,
                    ) as exc:
                        log_exception(
                            "updater.update_show_metadata.anime", exc, level=xbmc.LOGWARNING
                        )
    except Exception as exc:
        log_exception("updater.update_show_metadata", exc, level=xbmc.LOGWARNING)

    season = item.get("season")
    episode = item.get("episode")

    ep_poster_url = ""
    ep_plot = ""
    ep_title = ""
    ep_rating = None
    ep_vote_count = None
    ep_air_date = None
    ep_uniqueids = None
    ep_cast = None
    ep_writers = None
    ep_directors = None
    ep_runtime = None
    ep_episode_type = None
    ep_production_code = None
    ep_guest_stars = None

    if season is not None and episode is not None:
        try:
            ep_details = meta.get_episode_details(
                tmdb_id=tmdb_id, tvdb_id=tvdb_id, season=season, episode=episode
            )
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
                ep_cast = ep_details.get("cast")
                ep_crew = ep_details.get("crew", []) or []
                ep_writer_names = []
                ep_director_names = []
                for m in ep_crew:
                    name = m.get("name", "")
                    if not name:
                        continue
                    dept = m.get("department")
                    job = m.get("job")
                    if dept == "Writing" and job in ("Screenplay", "Writer", "Author", "Teleplay"):
                        if name not in ep_writer_names:
                            ep_writer_names.append(name)
                    if dept == "Directing" and job == "Director":
                        if name not in ep_director_names:
                            ep_director_names.append(name)
                ep_writers = ", ".join(ep_writer_names) if ep_writer_names else None
                ep_directors = ", ".join(ep_director_names) if ep_director_names else None
                ep_runtime = ep_details.get("runtime")
                ep_episode_type = ep_details.get("episode_type")
                ep_production_code = ep_details.get("production_code")
                ep_guest_stars = ", ".join(
                    s.get("name", "") for s in (ep_details.get("guest_stars") or [])
                )
        except (requests.RequestException, json.JSONDecodeError, KeyError, TypeError) as exc:
            log_exception("updater.update_show_metadata.episode", exc, level=xbmc.LOGWARNING)

    _show_rating = _tmdb_rating(show_details) if show_details else None
    _show_ratings = {}
    if _show_rating:
        _show_ratings["themoviedb"] = _show_rating
    _show_trakt = _fetch_trakt_rating(tmdb_id, "tvshow") if tmdb_id else None
    if _show_trakt:
        _show_ratings["trakt"] = _show_trakt
    show_ratings = (
        json.dumps({k: list(v) for k, v in _show_ratings.items()}) if _show_ratings else None
    )
    _show_tags = None
    if show_details:
        _show_tags = (
            ", ".join(show_details.get("keywords", [])) if show_details.get("keywords") else None
        )
    if addon is not None:
        try:
            if addon.getSetting("add_keywords_as_tags") != "true":
                _show_tags = None
        except Exception:
            pass
    _show_type = show_details.get("type") if show_details else None
    _show_original_language = show_details.get("original_language") if show_details else None
    _show_in_production = int(show_details.get("in_production") or 0) if show_details else None
    _show_languages = ", ".join(show_details.get("languages", [])) if show_details else None
    _show_networks = ", ".join(show_details.get("networks", [])) if show_details else None
    _show_popularity = show_details.get("popularity") if show_details else None
    _show_spoken_languages = (
        ", ".join(
            lang.get("iso_639_1", "") for lang in (show_details.get("spoken_languages") or [])
        )
        if show_details
        else None
    )
    _show_last_air_date = show_details.get("last_air_date") if show_details else None
    _show_next_episode_to_air = show_details.get("next_episode_to_air") if show_details else None
    _show_number_of_episodes = show_details.get("number_of_episodes") if show_details else None
    _show_homepage = show_details.get("homepage") if show_details else None
    _show_created_by = (
        ", ".join(c.get("name", "") for c in (show_details.get("created_by") or []))
        if show_details
        else None
    )
    _show_content_ratings = (
        json.dumps(show_details.get("content_ratings", {}))
        if show_details and show_details.get("content_ratings")
        else None
    )
    return {
        "show_title": show_title,
        "show_year": show_year,
        "season": season,
        "episode": episode,
        "tvdb_id": tvdb_id,
        "tmdb_id": tmdb_id,
        "anime": 1 if _is_show_anime(show_details) else 0,
        "anidb_id": None,
        "anilist_id": anilist_id,
        "mal_id": mal_id,
        "show_details": show_details,
        "ep_title": ep_title,
        "ep_plot": ep_plot,
        "ep_rating": ep_rating,
        "ep_vote_count": ep_vote_count,
        "ep_air_date": ep_air_date,
        "ep_poster_url": ep_poster_url,
        "ep_uniqueids": ep_uniqueids,
        "ep_cast": ep_cast,
        "ep_writers": ep_writers,
        "ep_directors": ep_directors,
        "ep_runtime": ep_runtime,
        "ep_episode_type": ep_episode_type,
        "ep_production_code": ep_production_code,
        "ep_guest_stars": ep_guest_stars,
        "show_ratings": show_ratings,
        "show_tags": _show_tags,
        "show_type": _show_type,
        "show_original_language": _show_original_language,
        "show_in_production": _show_in_production,
        "show_languages": _show_languages,
        "show_networks": _show_networks,
        "show_popularity": _show_popularity,
        "show_spoken_languages": _show_spoken_languages,
        "show_last_air_date": _show_last_air_date,
        "show_next_episode_to_air": _show_next_episode_to_air,
        "show_number_of_episodes": _show_number_of_episodes,
        "show_homepage": _show_homepage,
        "show_created_by": _show_created_by,
        "show_content_ratings": _show_content_ratings,
    }

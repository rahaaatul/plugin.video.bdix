"""
BDIX metadata.tvdb — TVDb v4 API client.

Extracted from resources/lib/metadata.py as part of the file/folder
reorganisation. No logic changes — pure structural split.
"""

import enum
import json
import time
import xbmc

from resources.lib.core.telemetry import log
from resources.lib.metadata.base import _RESPONSE_CACHE_SECONDS, _BaseClient

TVDB_BASE_URL = "https://api4.thetvdb.com/v4"
TVDB_API_KEY = "edae60dc-1b44-4bac-8db7-65c0aaf5258b"
TVDB_IMAGE_BASE = "https://artworks.thetvdb.com"


class ArtworkType(enum.IntEnum):
    BANNER = 1
    POSTER = 2
    BACKGROUND = 3
    ICON = 5
    SEASONPOSTER = 7
    CLEARART = 22
    CLEARLOGO = 23


MAX_IMAGES_NUMBER = 10


class TVDBClient(_BaseClient):
    """TVDb v4 API client — mirrors the official Kodi TVDB scrapers."""

    def __init__(self, language="en", search_language="", api_key=None, api_pin=None, addon=None):
        if api_key is None:
            from resources.lib.core.settings import get_tvdb_api_key

            api_key = get_tvdb_api_key(addon)
        super().__init__(TVDB_BASE_URL, api_key, language, search_language)
        self._token = None
        self._api_pin = api_pin
        self._token_fetched_at = 0.0
        self._token_ttl = 30 * 60  # Token expires after 30 minutes
        self.artwork_source = "tmdb"
        if addon is not None:
            try:
                lang = addon.getSetting("tmdb_preferred_language") or "en"
                if lang:
                    self.language = lang
                search_lang = addon.getSetting("tmdb_search_language") or ""
                self.search_language = search_lang or self.language
                self.artwork_source = addon.getSetting("artwork_source") or "tmdb"
            except Exception:
                pass

    def _get_auth_headers(self):
        """Get Bearer token headers, refreshing token if needed."""
        now = time.time()
        if self._token is None or now - self._token_fetched_at > self._token_ttl:
            try:
                login_info = {"apikey": self.api_key}
                ok, body, _error = self.http.post(
                    TVDB_BASE_URL + "/login",
                    json_data=login_info,
                    headers={
                        "User-Agent": self.http._default_headers.get("User-Agent"),
                        "Accept": "application/json",
                    },
                    timeout=15,
                )
                if not ok:
                    log(
                        f"BDIX metadata: TVDB login failed: {_error}",
                        xbmc.LOGERROR,
                    )
                    return {}
                data = json.loads(body)
                self._token = data["data"]["token"]
                self._token_fetched_at = now
            except (ValueError, KeyError, TypeError) as exc:
                log(
                    f"BDIX metadata: TVDB login parse failed: {exc}",
                    xbmc.LOGERROR,
                )
                return {}

        headers = dict(self.http._default_headers)
        headers.update(
            {
                "Accept": "application/json",
                "Authorization": f"Bearer {self._token}",
            }
        )
        return headers

    def _get(self, url, params=None, headers=None, cache_ttl=_RESPONSE_CACHE_SECONDS):
        return super()._get(
            url,
            params=params,
            headers=self._get_auth_headers(),
            cache_ttl=cache_ttl,
        )

    def _image_urls(self):
        return TVDB_IMAGE_BASE

    def poster_url(self, poster_path, size="original"):
        if not poster_path:
            return ""
        return TVDB_IMAGE_BASE + poster_path

    def backdrop_url(self, backdrop_path, size="original"):
        if not backdrop_path:
            return ""
        return TVDB_IMAGE_BASE + backdrop_path

    # -- Search --

    def search_tvshow(self, title, year=None):
        """Search TVDB for a TV show by title and optional year."""
        params = {"query": title}
        if year:
            params["year"] = str(year)

        response = self._get(TVDB_BASE_URL + "/search", params=params)
        if not response:
            return None

        results = response.get("results", [])
        if not results:
            return None

        def is_best(item):
            return item.get("name", "").lower() == title.lower() and (
                not year or str(item.get("firstAirDate", ""))[:4] == str(year)
            )

        bests = sorted(
            [r for r in results if is_best(r)],
            key=lambda r: r.get("popularity", 0),
            reverse=True,
        )
        if bests:
            return bests[0]
        return results[0]

    def search_movie(self, title, year=None):
        """Search TVDB for a movie by title and optional year."""
        params = {"query": title}
        if year:
            params["year"] = str(year)

        response = self._get(TVDB_BASE_URL + "/search", params=params)
        if not response:
            return None

        results = response.get("results", [])
        if not results:
            return None

        movies = [r for r in results if r.get("type") == "movie"]
        if not movies:
            movies = results

        def is_best(item):
            return item.get("name", "").lower() == title.lower() and (
                not year or str(item.get("year", "")) == str(year)
            )

        bests = sorted(
            [r for r in movies if is_best(r)],
            key=lambda r: r.get("popularity", 0),
            reverse=True,
        )
        if bests:
            return bests[0]
        return movies[0]

    def get_tv_details(self, tvdb_id):
        """Get full TV show details from TVDB."""
        if xbmc is not None:
            log(f"BDIX META: TVDB get_tv_details id={tvdb_id}", xbmc.LOGDEBUG)
        # Use extended endpoint so we get remoteIds (imdb/tmdb), status, etc.
        response = self._get(TVDB_BASE_URL + f"/series/{tvdb_id}?extended=true")
        if not response or response.get("error"):
            return None

        first_air_date = response.get("firstAirDate") or ""
        year = int(first_air_date[:4]) if first_air_date else None

        genres = [g["name"] for g in response.get("genres", [])]

        studio = [n["name"] for n in response.get("networks", [])]
        country = [c["name"] for c in response.get("productionCountries", [])]

        # Anime detection: Animation/Anime genre + JP/Japan country
        genres_text = ", ".join(genres).lower()
        country_text = ", ".join(country).lower()
        anime = ("animation" in genres_text or "anime" in genres_text) and (
            "jp" in country_text or "japan" in country_text
        )

        uniqueids = {"tvdb": str(response["id"])}
        if response.get("imdbId"):
            uniqueids["imdb"] = response.get("imdbId")
        for remote_id in response.get("remoteIds", []) or []:
            source_name = remote_id.get("sourceName", "")
            if source_name == "TheMovieDB.com" and remote_id.get("id"):
                uniqueids["tmdb"] = str(remote_id["id"])

        rating = float(response.get("rating") or 0)

        seasons = response.get("seasons", [])
        seasons_count = len([s for s in seasons if s.get("seasonNumber", 0) > 0])

        cast = []
        for actor in response.get("cast", []):
            cast.append(
                {
                    "name": actor.get("name", ""),
                    "role": actor.get("characterName", ""),
                    "thumbnail": self.poster_url(actor.get("imagePath")),
                    "order": actor.get("sortOrder", 0),
                }
            )

        artwork = self._parse_artwork(
            response.get("artworks", []),
            response.get("seasons", []),
        )

        status = None
        status_obj = response.get("status")
        if isinstance(status_obj, dict):
            status = status_obj.get("name")
        elif isinstance(status_obj, str):
            status = status_obj

        return {
            "id": response["id"],
            "title": response.get("name", ""),
            "tvshowtitle": response.get("name", ""),
            "original_title": response.get("originalName", ""),
            "year": year,
            "plot": response.get("overview", "") or "",
            "plotoutline": response.get("overview", "") or "",
            "tagline": "",
            "studio": studio,
            "genres": genres,
            "country": country,
            "rating": rating,
            "vote_count": int(response.get("voteCount") or 0),
            "poster_path": response.get("imagePath", "") or "",
            "backdrop_path": "",
            "poster_url": self.poster_url(response.get("imagePath")),
            "backdrop_url": "",
            "runtime": None,
            "premiered": first_air_date,
            "cast": cast,
            "uniqueids": uniqueids,
            "artwork": artwork,
            "anime": 1 if anime else 0,
            "mediatype": "tvshow",
            "seasons_count": seasons_count,
            "source": "tvdb",
            "status": status,
        }

    def get_episode_details(self, tvdb_id, season, episode):
        """Get episode details from TVDB."""
        response = self._get(TVDB_BASE_URL + f"/series/{tvdb_id}/episodes/summary")
        if not response:
            return None

        # TVDB v4 episodes endpoint returns all episodes; filter by season/episode
        episodes = response.get("episodes", [])
        for ep in episodes:
            if ep.get("seasonNumber") == season and ep.get("episodeNumber") == episode:
                ep_id = ep.get("id")
                air_date = ep.get("firstAired") or ""
                ep_year = int(air_date[:4]) if air_date else None

                # Fetch extended episode details for characters, contentRatings,
                # runtime (not present in the summary endpoint).
                extended = {}
                if ep_id is not None:
                    try:
                        ext = self._get(TVDB_BASE_URL + f"/episodes/{ep_id}?extended=true")
                        if ext and not ext.get("error"):
                            extended = ext
                    except (ValueError, TypeError, OSError):
                        extended = {}

                # Cast / guest stars / director / writer from characters
                guest_stars = []
                directors = []
                writers = []
                for char in extended.get("characters", []) or []:
                    ptype = char.get("peopleType", "")
                    name = char.get("personName", "")
                    if not name:
                        continue
                    if ptype == "Actor":
                        pass  # handled as guest stars below
                    elif ptype == "Director":
                        directors.append(name)
                    elif ptype == "Writer":
                        writers.append(name)
                    elif ptype == "Guest Star":
                        person_info = {"name": name}
                        thumbnail = char.get("image") or char.get("personImgURL")
                        if thumbnail:
                            if not thumbnail.startswith(TVDB_IMAGE_BASE):
                                thumbnail = TVDB_IMAGE_BASE + thumbnail
                            person_info["thumbnail"] = thumbnail
                        guest_stars.append(person_info)

                # Content rating (MPAA)
                mpaa = ""
                ratings = extended.get("contentRatings", []) or []
                if len(ratings) == 1:
                    mpaa = ratings[0].get("country", "") + ": " + ratings[0].get("name", "")
                if not mpaa:
                    for r in ratings:
                        if r.get("country") == "usa":
                            mpaa = "USA: " + r.get("name", "")

                # Tags
                tags = []
                for tag in extended.get("tagOptions", []) or []:
                    if tag.get("name"):
                        tags.append(tag["name"])

                runtime_minutes = extended.get("runtime") or 0

                details = {
                    "id": ep_id,
                    "title": ep.get("name", ""),
                    "plot": ep.get("overview", "") or "",
                    "rating": float(ep.get("rating") or 0),
                    "vote_count": int(ep.get("voteCount") or 0),
                    "air_date": air_date,
                    "premiered": air_date,
                    "date": air_date,
                    "year": ep_year,
                    "season": season,
                    "episode": episode,
                    "director": directors,
                    "writer": writers,
                    "mpaa": mpaa,
                    "duration": runtime_minutes * 60,
                    "poster_path": ep.get("imagePath", "") or "",
                    "backdrop_path": "",
                    "poster_url": self.poster_url(ep.get("imagePath")),
                    "backdrop_url": "",
                    "uniqueids": {"tvdb": str(ep_id)},
                    "mediatype": "episode",
                    "source": "tvdb",
                    "cast": guest_stars,
                    "tags": tags,
                }
                if ep.get("airsAfterSeason"):
                    details["sortseason"] = ep.get("airsAfterSeason")
                    details["sortepisode"] = 4096
                if ep.get("airsBeforeSeason"):
                    details["sortseason"] = ep.get("airsBeforeSeason")
                    details["sortepisode"] = 0
                if ep.get("airsBeforeEpisode"):
                    details["sortepisode"] = ep.get("airsBeforeEpisode")
                # Episode thumb artwork
                ep_image = ep.get("imagePath") or extended.get("imagePath")
                if ep_image:
                    details["thumb"] = self.poster_url(ep_image)
                return details
        return None

    def _parse_artwork(self, images, seasons=None):
        """Parse TVDB images into Kodi-style artwork dict.

        Categorises artwork by TVDB type (poster, background, banner, icon,
        clearart, clearlogo, season poster) with language-aware sorting and a
        per-type cap, mirroring the official Kodi TVDB scraper.
        """
        seasons = seasons or []
        lang = self.language.split("-")[0] if self.language else "en"

        def sorter(item):
            item_language = item.get("languageCode", "")
            score = item.get("score") or 0
            if item_language.lower() == lang.lower():
                return (3, score)
            if not item_language:
                return (2, score)
            if item_language.lower() == "en":
                return (1, score)
            return (0, score)

        def _build_list(imagelist):
            result = []
            for img in imagelist or []:
                result.append(
                    {
                        "url": TVDB_IMAGE_BASE + img.get("filePath", ""),
                        "preview": TVDB_IMAGE_BASE + img.get("filePath", ""),
                        "lang": img.get("languageCode", ""),
                    }
                )
            return result

        banners = []
        posters = []
        fanarts = []
        icons = []
        cleararts = []
        clearlogos = []
        season_posters = []

        for art in images:
            art_type = art.get("type")
            if art_type == ArtworkType.BANNER:
                banners.append(art)
            elif art_type == ArtworkType.POSTER:
                posters.append(art)
            elif art_type == ArtworkType.BACKGROUND:
                fanarts.append(art)
            elif art_type == ArtworkType.ICON:
                icons.append(art)
            elif art_type == ArtworkType.CLEARART:
                cleararts.append(art)
            elif art_type == ArtworkType.CLEARLOGO:
                clearlogos.append(art)
            elif art_type == ArtworkType.SEASONPOSTER:
                season_id = art.get("seasonId", -1)
                season = next((s for s in seasons if s.get("id", -2) == season_id), None)
                if season:
                    season_posters.append(
                        (
                            art.get("image", "") or art.get("filePath", ""),
                            season.get("number", 0),
                        )
                    )

        banners.sort(key=sorter, reverse=True)
        posters.sort(key=sorter, reverse=True)
        fanarts.sort(key=sorter, reverse=True)
        icons.sort(key=sorter, reverse=True)
        cleararts.sort(key=sorter, reverse=True)
        clearlogos.sort(key=sorter, reverse=True)

        def _to_list(items):
            return [
                {
                    "url": TVDB_IMAGE_BASE + i.get("filePath", ""),
                    "preview": TVDB_IMAGE_BASE + i.get("filePath", ""),
                    "lang": i.get("languageCode", ""),
                }
                for i in items[:MAX_IMAGES_NUMBER]
            ]

        return {
            "poster": _to_list(posters),
            "fanart": _to_list(fanarts),
            "banner": _to_list(banners),
            "icon": _to_list(icons),
            "clearart": _to_list(cleararts),
            "clearlogo": _to_list(clearlogos),
            "season_posters": season_posters,
        }

    def get_movie_details(self, tmdb_id):
        """TVDB has no movie details. Returns None so MetadataClient falls back to TMDB."""
        return None

    def get_season_details(self, tvdb_id, season_number):
        """Get season details from TVDB (/seasons/{id}?extended=true)."""
        response = self._get(TVDB_BASE_URL + f"/seasons/{season_number}?extended=true")
        if not response or response.get("error"):
            return None
        air_date = response.get("firstAired") or ""
        return {
            "id": response.get("id"),
            "season_number": response.get("seasonNumber"),
            "name": response.get("name", "") or "",
            "overview": response.get("overview", "") or "",
            "air_date": air_date,
            "poster_path": response.get("imagePath", "") or "",
            "poster_url": self.poster_url(response.get("imagePath")),
            "episode_count": response.get("episodeCount"),
        }

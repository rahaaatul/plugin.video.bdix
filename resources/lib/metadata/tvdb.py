"""
BDIX metadata.tvdb — TVDb v4 API client.

Extracted from resources/lib/metadata.py as part of the file/folder
reorganisation. No logic changes — pure structural split.
"""

import json
import time
import xbmc

from resources.lib.core.telemetry import log
from resources.lib.metadata.base import _BaseClient

TVDB_BASE_URL = "https://api4.thetvdb.com/v4"
TVDB_API_KEY = "edae60dc-1b44-4bac-8db7-65c0aaf5258b"
TVDB_IMAGE_BASE = "https://artworks.thetvdb.com"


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

    def _get(self, url, params=None, headers=None):
        ok, body, error = self.http.get(
            url, params=params, headers=self._get_auth_headers(), timeout=15
        )
        if not ok:
            log(
                f"BDIX metadata: TVDB API error fetching {url}: {error}",
                xbmc.LOGERROR,
            )
            return None
        try:
            return json.loads(body)
        except (ValueError, TypeError) as exc:
            log(
                f"BDIX metadata: TVDB JSON decode failed for {url}: {exc}",
                xbmc.LOGERROR,
            )
            return None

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
        response = self._get(TVDB_BASE_URL + f"/series/{tvdb_id}")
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
        anime = (
            ("animation" in genres_text or "anime" in genres_text)
            and ("jp" in country_text or "japan" in country_text)
        )

        uniqueids = {"tvdb": str(response["id"])}
        if response.get("imdbId"):
            uniqueids["imdb"] = response.get("imdbId")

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

        artwork = self._parse_artwork(response.get("images", []))

        return {
            "id": response["id"],
            "title": response.get("name", ""),
            "original_title": response.get("originalName", ""),
            "year": year,
            "plot": response.get("overview", "") or "",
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
                air_date = ep.get("firstAired") or ""
                ep_year = int(air_date[:4]) if air_date else None
                return {
                    "id": ep.get("id"),
                    "title": ep.get("name", ""),
                    "plot": ep.get("overview", "") or "",
                    "rating": float(ep.get("rating") or 0),
                    "vote_count": int(ep.get("voteCount") or 0),
                    "air_date": air_date,
                    "year": ep_year,
                    "season": season,
                    "episode": episode,
                    "poster_path": ep.get("imagePath", "") or "",
                    "backdrop_path": "",
                    "poster_url": self.poster_url(ep.get("imagePath")),
                    "backdrop_url": "",
                    "uniqueids": {"tvdb": str(ep.get("id"))},
                    "mediatype": "episode",
                    "source": "tvdb",
                }
        return None

    def _parse_artwork(self, images):
        """Parse TVDB images into Kodi-style artwork dict."""
        artwork = {
            "poster": [],
            "fanart": [],
            "clearlogo": [],
            "keyart": [],
        }
        lang = self.language.split("-")[0] if self.language else "en"

        def _build_list(imagelist, languages):
            result = []
            for img in imagelist:
                if languages and img.get("languageCode", "").lower() not in [
                    lang.lower() for lang in languages
                ]:
                    continue
                result.append(
                    {
                        "url": TVDB_IMAGE_BASE + img.get("filePath", ""),
                        "preview": TVDB_IMAGE_BASE + img.get("filePath", ""),
                        "lang": img.get("languageCode"),
                    }
                )
            return result

        posters = _build_list(images, [lang])
        if not posters:
            posters = _build_list(images, ["en"])
        artwork["poster"] = posters

        backdrops = _build_list(images, [lang])
        if not backdrops:
            backdrops = _build_list(images, ["en"])
        artwork["fanart"] = backdrops

        return artwork

    def get_movie_details(self, tmdb_id):
        """TVDB has no movie details. Returns None so MetadataClient falls back to TMDB."""
        return None


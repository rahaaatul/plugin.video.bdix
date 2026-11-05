"""
BDIX metadata.tmdb — TMDB v3 API client.

Extracted from resources/lib/metadata.py as part of the file/folder
reorganisation. No logic changes — pure structural split.
"""

import time
import xbmc

from resources.lib.core.logger import log
from resources.lib.metadata.base import _CONFIG_CACHE_SECONDS, _BaseClient

TMDB_BASE_URL = "https://api.themoviedb.org/3"
TMDB_API_KEY = "f090bb54758cabf231fb605d3e3e0468"
TMDB_IMAGE_BASE = "https://image.tmdb.org/t/p/"
TMDB_POSTER_SIZE = "w780"
TMDB_BACKDROP_SIZE = "original"


class TMDBClient(_BaseClient):
    """TMDB v3 API client — mirrors the official Kodi metadata scraper."""

    def __init__(self, language="en", search_language="", api_key=None, addon=None):
        if api_key is None:
            from resources.lib.core.settings import get_tmdb_api_key
            api_key = get_tmdb_api_key(addon)
        super().__init__(TMDB_BASE_URL, api_key, language, search_language)
        
        self._image_base = None
        self._config_fetched_at = 0.0

    def _image_urls(self):
        """Fetch and cache image base URLs from TMDB configuration (30-day expiry)."""
        now = time.time()
        if (
            self._image_base is None
            or now - self._config_fetched_at > _CONFIG_CACHE_SECONDS
        ):
            try:
                config = self._get(
                    TMDB_BASE_URL + "/configuration", params={"api_key": self.api_key}
                )
                if config and config.get("images"):
                    self._image_base = config["images"].get(
                        "secure_base_url", TMDB_IMAGE_BASE
                    )
                else:
                    self._image_base = TMDB_IMAGE_BASE
            except (Exception, ValueError, OSError) as exc:
                log(
                    f"BDIX metadata: TMDB config fetch failed: {exc}",
                    xbmc.LOGWARNING,
                )
                self._image_base = TMDB_IMAGE_BASE
            self._config_fetched_at = now
        return self._image_base

    def poster_url(self, poster_path, size=TMDB_POSTER_SIZE):
        if not poster_path:
            return ""
        return self._image_urls() + size + poster_path

    def backdrop_url(self, backdrop_path, size=TMDB_BACKDROP_SIZE):
        if not backdrop_path:
            return ""
        return self._image_urls() + size + backdrop_path

    # -- Search --

    def search_movie(self, title, year=None):
        """Search TMDB for a movie by title and optional year."""
        if xbmc is not None:
            log(
                f"BDIX META: TMDB search_movie title={title} year={year}",
                xbmc.LOGDEBUG,
            )
        params = {"query": title}
        if year:
            params["year"] = str(year)
        params["api_key"] = self.api_key
        if self.language:
            params["language"] = self.language

        response = self._get(TMDB_BASE_URL + "/search/movie", params=params)
        if not response:
            return None

        results = response.get("results", [])
        if not results:
            return None

        def is_best(item):
            return item.get("title", "").lower() == title.lower() and (
                not year or item.get("release_date", "").startswith(str(year))
            )

        bests = sorted(
            [r for r in results if is_best(r)],
            key=lambda r: r.get("popularity", 0),
            reverse=True,
        )
        if bests:
            return bests[0]
        return results[0]

    def get_movie_details(self, tmdb_id):
        """Get full movie details from TMDB."""
        if xbmc is not None:
            log(f"BDIX META: TMDB get_movie_details id={tmdb_id}", xbmc.LOGDEBUG)
        params = {
            "append_to_response": "trailers,images,releases,credits,keywords,external_ids",
            "api_key": self.api_key,
        }
        if self.language:
            params["language"] = self.language

        response = self._get(TMDB_BASE_URL + f"/movie/{tmdb_id}", params=params)
        if not response or response.get("error"):
            return None

        release_date = response.get("release_date") or ""
        year = int(release_date[:4]) if release_date else None

        genres = [g["name"] for g in response.get("genres", [])]

        cast = []
        for actor in response.get("credits", response.get("casts", {})).get("cast", []):
            cast.append(
                {
                    "name": actor.get("name", ""),
                    "role": actor.get("character", ""),
                    "thumbnail": self.poster_url(actor.get("profile_path"), size="w185")
                    if actor.get("profile_path")
                    else "",
                    "order": actor.get("order", 0),
                }
            )

        studio = [c["name"] for c in response.get("production_companies", [])]
        country = [c["name"] for c in response.get("production_countries", [])]

        uniqueids = {"tmdb": str(response["id"])}
        if response.get("imdb_id"):
            uniqueids["imdb"] = response["imdb_id"]

        external_ids = response.get("external_ids") or {}
        tvdb_id = external_ids.get("tvdb_id")
        if tvdb_id is not None:
            try:
                tvdb_id = int(tvdb_id)
            except (ValueError, TypeError):
                tvdb_id = None

        rating = float(response.get("vote_average") or 0)

        # MPAA certification from releases
        mpaa = None
        for country_info in response.get("releases", {}).get("countries", []):
            if country_info.get("iso_3166_1") == "US" and country_info.get(
                "certification"
            ):
                mpaa = country_info["certification"]
                break

        # Trailer from YouTube
        trailer = None
        trailers = response.get("trailers", {}).get("youtube", [])
        if trailers:
            trailer = (
                "plugin://plugin.video.youtube/play/?video_id=" + trailers[0]["source"]
            )

        # Collection
        collection = None
        if response.get("belongs_to_collection"):
            coll = response["belongs_to_collection"]
            collection = {
                "name": coll.get("name"),
                "overview": coll.get("overview"),
                "poster_path": coll.get("poster_path"),
                "backdrop_path": coll.get("backdrop_path"),
            }

        return {
            "id": response["id"],
            "tvdb_id": tvdb_id,
            "title": response.get("title", ""),
            "original_title": response.get("original_title", ""),
            "year": year,
            "plot": response.get("overview", "") or "",
            "tagline": response.get("tagline", "") or "",
            "studio": studio,
            "genres": genres,
            "country": country,
            "rating": rating,
            "vote_count": int(response.get("vote_count") or 0),
            "poster_path": response.get("poster_path", "") or "",
            "backdrop_path": response.get("backdrop_path", "") or "",
            "poster_url": self.poster_url(response.get("poster_path")),
            "backdrop_url": self.backdrop_url(response.get("backdrop_path")),
            "runtime": int(response.get("runtime") or 0) * 60
            if response.get("runtime")
            else None,
            "premiered": release_date,
            "mpaa": mpaa,
            "trailer": trailer,
            "collection": collection,
            "cast": cast,
            "uniqueids": uniqueids,
            "artwork": self._parse_artwork(response.get("images", {}), collection),
            "mediatype": "movie",
            "source": "tmdb",
        }

    def _parse_artwork(self, images, collection=None):
        """Parse TMDb images into Kodi-style artwork dict with language fallbacks."""

        def _build_list(imagelist, languages):
            result = []
            for img in imagelist:
                if languages and img.get("iso_639_1") not in languages:
                    continue
                if img.get("file_path", "").endswith(".svg"):
                    continue
                result.append(
                    {
                        "url": self._image_urls() + "original" + img["file_path"],
                        "preview": self._image_urls() + "w780" + img["file_path"],
                        "lang": img.get("iso_639_1"),
                    }
                )
            return result

        lang = self.language.split("-")[0] if self.language else "en"
        artwork = {}

        posters = _build_list(images.get("posters", []), [lang])
        if not posters:
            posters = _build_list(images.get("posters", []), ["en"])
        if not posters:
            posters = _build_list(images.get("posters", []), [])
        artwork["poster"] = posters

        backdrops = _build_list(images.get("backdrops", []), [lang])
        if not backdrops:
            backdrops = _build_list(images.get("backdrops", []), ["en"])
        if not backdrops:
            backdrops = _build_list(images.get("backdrops", []), [])
        artwork["fanart"] = backdrops

        logos = _build_list(images.get("logos", []), [lang])
        if not logos:
            logos = _build_list(images.get("logos", []), [])
        artwork["clearlogo"] = logos

        keyart = _build_list(images.get("posters", []), [lang])
        if not keyart:
            keyart = _build_list(images.get("posters", []), [])
        artwork["keyart"] = keyart

        if collection:
            set_posters = _build_list(collection.get("posters", []), [lang])
            if not set_posters:
                set_posters = _build_list(collection.get("posters", []), [])
            artwork["set.poster"] = set_posters

            set_fanart = _build_list(collection.get("backdrops", []), [lang])
            if not set_fanart:
                set_fanart = _build_list(collection.get("backdrops", []), [])
            artwork["set.fanart"] = set_fanart

        return artwork

    # --- TV API stubs (TMDB is movie-primary; MetadataClient falls back to TVDB) ---

    def search_tvshow(self, title, year=None):
        """TMDB has no TV search. Returns None so MetadataClient falls back to TVDB."""
        return None

    def find(self, external_id, external_source="tvdb_id"):
        """Use TMDB Find endpoint to map an external ID to a TMDB ID.

        Args:
            external_id: The external ID (e.g. "83322" for tvdb_id).
            external_source: The source type — "tvdb_id", "imdb_id", etc.

        Returns:
            dict with "tmdb_id" and optionally "tvdb_id", "name", etc., or None.
        """
        response = self._get(
            TMDB_BASE_URL + f"/find/{external_id}",
            params={"api_key": self.api_key, "external_source": external_source},
        )
        if not response:
            return None

        # Prefer TV results, fall back to movie results
        results = response.get("tv_results") or response.get("movie_results") or []
        if not results:
            return None

        r = results[0]
        return {
            "tmdb_id": r.get("id"),
            "tvdb_id": external_id if external_source == "tvdb_id" else None,
            "imdb_id": r.get("external_ids", {}).get("imdb_id"),
            "name": r.get("name") or r.get("title"),
            "original_name": r.get("original_name") or r.get("original_title"),
            "first_air_date": r.get("first_air_date") or r.get("release_date"),
            "media_type": r.get("media_type"),
        }

    def get_tv_details(self, tvdb_id):
        """TMDB has no TV details. Returns None so MetadataClient falls back to TVDB."""
        return None

    def get_episode_details(self, tvdb_id, season, episode):
        """TMDB has no episode details. Returns None so MetadataClient falls back to TVDB."""
        return None

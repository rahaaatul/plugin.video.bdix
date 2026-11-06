"""
BDIX metadata.tmdb — TMDB v3 API client.

Extracted from resources/lib/metadata.py as part of the file/folder
reorganisation. No logic changes — pure structural split.
"""

try:
    import requests
except ImportError:  # pragma: no cover - Kodi provides script.module.requests
    requests = None

import time
import xbmc

from resources.lib.core.telemetry import log, log_exception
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

        self.addon = addon
        self.cert_country = "US"
        self.cert_prefix = ""
        self.language = "en"
        self.search_language = ""
        self.artwork_source = "tmdb"
        self.enable_trailer = True
        if addon is not None:
            try:
                lang = addon.getSetting("tmdb_preferred_language") or "en"
                if lang:
                    self.language = lang
                search_lang = addon.getSetting("tmdb_search_language") or ""
                self.search_language = search_lang or self.language
                cc = addon.getSetting("tmdb_cert_country") or "US"
                if cc:
                    self.cert_country = cc.upper()
                cp = addon.getSetting("tmdb_cert_prefix") or ""
                if cp:
                    self.cert_prefix = cp
                self.artwork_source = addon.getSetting("artwork_source") or "tmdb"
                self.enable_trailer = addon.getSetting("enable_trailer") != "false"
            except Exception:
                pass
        self._image_base = None
        self._config_fetched_at = 0.0

    def _image_urls(self):
        """Fetch and cache image base URLs from TMDB configuration (30-day expiry)."""
        now = time.time()
        if self._image_base is None or now - self._config_fetched_at > _CONFIG_CACHE_SECONDS:
            try:
                config = self._get(
                    TMDB_BASE_URL + "/configuration",
                    params={"api_key": self.api_key},
                    cache_ttl=_CONFIG_CACHE_SECONDS,
                )
                if config and config.get("images"):
                    self._image_base = config["images"].get("secure_base_url", TMDB_IMAGE_BASE)
                else:
                    self._image_base = TMDB_IMAGE_BASE
            except (requests.RequestException, ValueError, OSError) as exc:
                log_exception("tmdb.config_fetch", exc, level=xbmc.LOGWARNING)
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

    def get_movie_details(self, tmdb_id, tvdb_artwork=None):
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

        _credits = response.get("credits", response.get("casts", {})) or {}
        writers = []
        directors = []
        for member in _credits.get("crew", []):
            name = member.get("name", "")
            if not name:
                continue
            if member.get("department") == "Writing" and member.get("job") in (
                "Screenplay",
                "Writer",
                "Author",
            ):
                if name not in writers:
                    writers.append(name)
            if member.get("department") == "Directing" and member.get("job") == "Director":
                if name not in directors:
                    directors.append(name)

        tags = [
            k.get("name", "")
            for k in (response.get("keywords", {}) or {}).get("keywords", [])
            if k.get("name")
        ]

        cast = []
        for actor in _credits.get("cast", []):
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
            if country_info.get("iso_3166_1") == self.cert_country and country_info.get(
                "certification"
            ):
                mpaa = country_info["certification"]
                break

        # Trailer from YouTube
        trailer = None
        if self.enable_trailer:
            trailers = response.get("trailers", {}).get("youtube", [])
            if trailers:
                trailer = "plugin://plugin.video.youtube/play/?video_id=" + trailers[0]["source"]

        # Collection
        collection = None
        if response.get("belongs_to_collection"):
            coll = response["belongs_to_collection"]
            collection = {
                "id": coll.get("id"),
                "name": coll.get("name"),
                "overview": coll.get("overview"),
                "poster_path": coll.get("poster_path"),
                "backdrop_path": coll.get("backdrop_path"),
            }
            try:
                full_coll = self.get_moviecollection(int(coll["id"]))
                if full_coll:
                    collection["posters"] = full_coll.get("posters", []) or []
                    collection["backdrops"] = full_coll.get("backdrops", []) or []
            except (ValueError, TypeError, OSError):
                pass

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
            "runtime": int(response.get("runtime") or 0) * 60 if response.get("runtime") else None,
            "premiered": release_date,
            "mpaa": mpaa,
            "trailer": trailer,
            "collection": collection,
            "cast": cast,
            "writers": writers,
            "directors": directors,
            "tags": tags,
            "uniqueids": uniqueids,
            "artwork": self._merge_fanarttv(
                self._parse_artwork(response.get("images", {}), collection),
                self.get_fanarttv_artwork(tmdb_id=response["id"], mediatype="movie"),
                tvdb_artwork=tvdb_artwork,
                mediatype="movie",
            ),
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
        artwork["landscape"] = backdrops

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
            artwork["set.landscape"] = set_fanart

            set_keyart = _build_list(collection.get("posters", []), [lang])
            if not set_keyart:
                set_keyart = _build_list(collection.get("posters", []), [])
            artwork["set.keyart"] = set_keyart

        return artwork

    # --- TV API (TMDB has full TV support; TVDB is the fallback) ---

    def search_tvshow(self, title, year=None):
        """Search TMDB for a TV show by title and optional year."""
        params = {
            "api_key": self.api_key,
            "query": title,
        }
        if year:
            params["first_air_date_year"] = str(year)

        response = self._get(TMDB_BASE_URL + "/search/tv", params=params)
        if not response:
            return None

        results = response.get("results", [])
        if not results:
            return None

        r = results[0]
        return {
            "id": r["id"],
            "tmdb_id": r["id"],
            "name": r.get("name"),
            "original_name": r.get("original_name"),
            "first_air_date": r.get("first_air_date"),
            "year": (int(r["first_air_date"][:4]) if r.get("first_air_date") else year),
            "overview": r.get("overview", "") or "",
            "poster_path": r.get("poster_path"),
            "backdrop_path": r.get("backdrop_path"),
            "vote_average": r.get("vote_average"),
            "vote_count": r.get("vote_count"),
            "genre_ids": r.get("genre_ids", []),
            "origin_country": r.get("origin_country", []),
            "original_language": r.get("original_language"),
            "popularity": r.get("popularity"),
            "media_type": "tv",
        }

    def get_tv_details(self, tmdb_id, tvdb_artwork=None):
        """Get TV show details from TMDB.

        Returns a dict compatible with the unified MetadataClient contract:
        title, original_title, year, poster_url, backdrop_url, plot, tagline,
        rating, vote_count, genres (list), studio (list), country (list),
        premiered, mpaa, trailer, artwork (dict), collection (dict or None),
        cast (list), uniqueids (dict), seasons_count.
        """
        response = self._get(
            TMDB_BASE_URL + f"/tv/{tmdb_id}",
            params={
                "api_key": self.api_key,
                "append_to_response": "external_ids,images,credits,aggregate_credits,keywords,content_ratings,videos",
            },
        )
        if not response or not response.get("id"):
            return None

        first_air_date = response.get("first_air_date") or ""
        year = int(first_air_date[:4]) if first_air_date else None

        genres = [g.get("name", "") for g in response.get("genres", [])]
        studios = [c.get("name", "") for c in response.get("production_companies", [])]
        countries = list(response.get("origin_country", []))

        uniqueids = response.get("external_ids", {}) or {}
        if uniqueids.get("tvdb_id"):
            try:
                uniqueids["tvdb"] = str(int(uniqueids["tvdb_id"]))
            except (ValueError, TypeError):
                uniqueids["tvdb"] = uniqueids["tvdb_id"]

        images = response.get("images", {}) or {}
        lang = self.language.split("-")[0] if self.language else "en"

        def _build(imagelist, langs):
            result = []
            for img in imagelist:
                if langs and img.get("iso_639_1") not in langs:
                    continue
                if img.get("file_path", "").endswith(".svg"):
                    continue
                result.append(
                    {
                        "url": TMDB_IMAGE_BASE + "original" + img["file_path"],
                        "preview": TMDB_IMAGE_BASE + "w780" + img["file_path"],
                        "lang": img.get("iso_639_1"),
                    }
                )
            return result

        artwork = {}
        posters = (
            _build(images.get("posters", []), [lang])
            or _build(images.get("posters", []), ["en"])
            or _build(images.get("posters", []), [])
        )
        artwork["poster"] = posters
        backdrops = (
            _build(images.get("backdrops", []), [lang])
            or _build(images.get("backdrops", []), ["en"])
            or _build(images.get("backdrops", []), [])
        )
        artwork["fanart"] = backdrops
        artwork["landscape"] = backdrops
        logos = _build(images.get("logos", []), [lang]) or _build(images.get("logos", []), [])
        artwork["clearlogo"] = logos
        keyart = _build(images.get("posters", []), [lang]) or _build(images.get("posters", []), [])
        artwork["keyart"] = keyart

        # MPAA / content rating from content_ratings
        mpaa = ""
        content_ratings = response.get("content_ratings", {}) or {}
        preferred = [self.cert_country] + ["US", "GB", "CA", "AU"]
        seen = set()
        for iso in preferred:
            if iso in seen:
                continue
            seen.add(iso)
            for result in content_ratings.get("results", []):
                if result.get("iso_3166_1") == iso and result.get("rating"):
                    mpaa = result["rating"]
                    break
            if mpaa:
                break
        if mpaa and self.cert_prefix:
            mpaa = self.cert_prefix + mpaa

        # Trailer from YouTube
        tv_trailer = ""
        if self.enable_trailer:
            for v in (response.get("videos", {}) or {}).get("results", []):
                if v.get("site") == "YouTube" and v.get("type") == "Trailer":
                    tv_trailer = "plugin://plugin.video.youtube/play/?video_id=" + v["key"]
                    break
            if not tv_trailer:
                for v in (response.get("videos", {}) or {}).get("results", []):
                    if v.get("site") == "YouTube":
                        tv_trailer = "plugin://plugin.video.youtube/play/?video_id=" + v["key"]
                        break

        tv_writers = []
        for creator in response.get("created_by", []) or []:
            name = creator.get("name", "")
            if name and name not in tv_writers:
                tv_writers.append(name)
        _tv_credits = response.get("credits", {}) or {}
        for member in _tv_credits.get("crew", []):
            name = member.get("name", "")
            if not name:
                continue
            if member.get("department") == "Writing" and member.get("job") in (
                "Screenplay",
                "Writer",
                "Author",
                "Teleplay",
            ):
                if name not in tv_writers:
                    tv_writers.append(name)

        raw_cast = (response.get("aggregate_credits", {}) or {}).get("cast", [])
        if not raw_cast:
            raw_cast = (response.get("credits", {}) or {}).get("cast", [])

        cast = []
        for actor in raw_cast:
            roles = actor.get("roles") or []
            if roles:
                role = roles[0].get("character", "") or ""
            else:
                role = actor.get("character", "") or actor.get("role", "") or ""
            profile_path = actor.get("profile_path")
            cast.append(
                {
                    "name": actor.get("name", "") or "",
                    "role": role,
                    "thumbnail": (TMDB_IMAGE_BASE + "w185" + profile_path if profile_path else ""),
                    "order": actor.get("order", 0),
                }
            )

        return {
            "id": response["id"],
            "tmdb_id": response["id"],
            "tvdb_id": uniqueids.get("tvdb_id"),
            "title": response.get("name", ""),
            "original_title": response.get("original_name", ""),
            "year": year,
            "plot": response.get("overview", "") or "",
            "tagline": response.get("tagline", "") or "",
            "studio": studios,
            "genres": genres,
            "country": countries,
            "rating": response.get("vote_average"),
            "vote_count": response.get("vote_count"),
            "poster_path": response.get("poster_path", "") or "",
            "backdrop_path": response.get("backdrop_path", "") or "",
            "poster_url": (
                TMDB_IMAGE_BASE + TMDB_POSTER_SIZE + response["poster_path"]
                if response.get("poster_path")
                else ""
            ),
            "backdrop_url": (
                TMDB_IMAGE_BASE + TMDB_BACKDROP_SIZE + response["backdrop_path"]
                if response.get("backdrop_path")
                else ""
            ),
            "runtime": (
                response.get("episode_run_time", [None])[0]
                if response.get("episode_run_time")
                else None
            ),
            "premiered": first_air_date,
            "mpaa": mpaa,
            "trailer": tv_trailer,
            "artwork": self._merge_fanarttv(
                artwork,
                self.get_fanarttv_artwork(
                    tmdb_id=response["id"], tvdb_id=response.get("tvdb_id"), mediatype="tv"
                ),
                tvdb_artwork=tvdb_artwork,
                mediatype="tv",
            ),
            "collection": None,
            "cast": cast,
            "writers": tv_writers,
            "uniqueids": uniqueids,
            "seasons_count": response.get("number_of_seasons"),
            "mediatype": "tvshow",
            "source": "tmdb",
            "type": response.get("type"),
            "status": response.get("status"),
            "original_language": response.get("original_language"),
            "in_production": response.get("in_production"),
            "languages": response.get("spoken_languages", []),
            "networks": [n.get("name", "") for n in response.get("networks", [])],
            "keywords": [
                k.get("name", "") for k in (response.get("keywords", {}) or {}).get("results", [])
            ],
        }

    def get_episode_details(self, tmdb_id, season, episode):
        """Get episode details from TMDB.

        Returns a dict with episode_number, season_number, name, overview,
        air_date, runtime, vote_average, vote_count, still_path, crew,
        guest_stars, episode_type, production_code, show_id.
        """
        response = self._get(
            TMDB_BASE_URL + f"/tv/{tmdb_id}/season/{season}/episode/{episode}",
            params={"api_key": self.api_key},
        )
        if not response:
            return None

        still_path = response.get("still_path")
        guest_cast = []
        for actor in response.get("guest_stars", []) or []:
            profile_path = actor.get("profile_path")
            guest_cast.append(
                {
                    "name": actor.get("name", "") or "",
                    "role": actor.get("character", "") or "",
                    "thumbnail": (TMDB_IMAGE_BASE + "w185" + profile_path if profile_path else ""),
                    "order": actor.get("order", 0),
                }
            )
        return {
            "id": response.get("id"),
            "episode_number": response.get("episode_number"),
            "season_number": response.get("season_number"),
            "name": response.get("name", "") or "",
            "overview": response.get("overview", "") or "",
            "air_date": response.get("air_date"),
            "runtime": response.get("runtime"),
            "vote_average": response.get("vote_average"),
            "vote_count": response.get("vote_count"),
            "still_path": still_path,
            "still_url": (TMDB_IMAGE_BASE + TMDB_POSTER_SIZE + still_path if still_path else ""),
            "episode_type": response.get("episode_type"),
            "production_code": response.get("production_code"),
            "show_id": response.get("show_id"),
            "crew": response.get("crew", []),
            "guest_stars": response.get("guest_stars", []),
            "cast": guest_cast,
            "tmdb_id": response.get("id"),
        }

    def get_season_details(self, tmdb_id, season):
        """Get season details from TMDB (title, overview, poster_path)."""
        response = self._get(
            TMDB_BASE_URL + f"/tv/{tmdb_id}/season/{season}",
            params={"api_key": self.api_key},
        )
        if not response:
            return None
        poster_path = response.get("poster_path")
        return {
            "id": response.get("id"),
            "season_number": response.get("season_number"),
            "name": response.get("name", "") or "",
            "overview": response.get("overview", "") or "",
            "air_date": response.get("air_date"),
            "poster_path": poster_path,
            "poster_url": (TMDB_IMAGE_BASE + TMDB_POSTER_SIZE + poster_path if poster_path else ""),
            "episode_count": response.get("episode_count"),
        }

    def _merge_fanarttv(self, artwork, fanart, tvdb_artwork=None, mediatype="movie"):
        """Merge TVDB and fanart.tv artwork into TMDb artwork dict.

        Source ordering: primary source first, TMDB as first fallback if not
        primary, remaining source last.  All sources are always merged — none
        are disabled.
        """
        if not fanart and not tvdb_artwork:
            return artwork
        if mediatype == "tv":
            fanarttv_posters = fanart.get("tvposter") or []
            fanarttv_backgrounds = fanart.get("tvbackground") or []
            fanarttv_logos = fanart.get("tvlogo") or []
            fanarttv_cleararts = fanart.get("tvclearart") or fanart.get("clearart") or []
            fanarttv_discarts = fanart.get("tvdiscart") or fanart.get("discart") or []
            fanarttv_banners = fanart.get("tvbanner") or fanart.get("banner") or []
        else:
            fanarttv_posters = fanart.get("movieposter") or []
            fanarttv_backgrounds = fanart.get("moviebackground") or []
            fanarttv_logos = fanart.get("movielogo") or []
            fanarttv_cleararts = fanart.get("movieclearart") or []
            fanarttv_discarts = fanart.get("moviediscart") or []
            fanarttv_banners = fanart.get("moviebanner") or []

        def _to_list(items):
            out = []
            for it in items or []:
                if isinstance(it, dict) and it.get("url"):
                    out.append(
                        {
                            "url": it["url"],
                            "preview": it.get("url"),
                            "lang": it.get("lang", ""),
                        }
                    )
            return out

        fanarttv_posters = _to_list(fanarttv_posters)
        fanarttv_backgrounds = _to_list(fanarttv_backgrounds)
        fanarttv_logos = _to_list(fanarttv_logos)
        fanarttv_cleararts = _to_list(fanarttv_cleararts)
        fanarttv_discarts = _to_list(fanarttv_discarts)
        fanarttv_banners = _to_list(fanarttv_banners)

        tmdb_posters = artwork.get("poster", [])
        tmdb_backgrounds = artwork.get("fanart", [])
        tmdb_logos = artwork.get("clearlogo", [])
        tmdb_keyarts = artwork.get("keyart", [])
        tmdb_discarts = artwork.get("discart", [])
        tmdb_banners = artwork.get("banner", [])

        tvdb_posters = tvdb_artwork.get("poster", []) if tvdb_artwork else []
        tvdb_backgrounds = tvdb_artwork.get("fanart", []) if tvdb_artwork else []
        tvdb_logos = tvdb_artwork.get("clearlogo", []) if tvdb_artwork else []
        tvdb_keyarts = tvdb_artwork.get("keyart", []) if tvdb_artwork else []
        tvdb_discarts = tvdb_artwork.get("discart", []) if tvdb_artwork else []
        tvdb_banners = tvdb_artwork.get("banner", []) if tvdb_artwork else []

        def order_three(tmdb_l, tvdb_l, fanarttv_l):
            if self.artwork_source == "tmdb":
                return tmdb_l + tvdb_l + fanarttv_l
            if self.artwork_source == "tvdb":
                return tvdb_l + tmdb_l + fanarttv_l
            if self.artwork_source == "fanarttv":
                return fanarttv_l + tmdb_l + tvdb_l
            return tmdb_l + tvdb_l + fanarttv_l

        artwork["poster"] = order_three(tmdb_posters, tvdb_posters, fanarttv_posters)
        artwork["fanart"] = order_three(tmdb_backgrounds, tvdb_backgrounds, fanarttv_backgrounds)
        artwork["landscape"] = artwork["fanart"]
        artwork["clearlogo"] = order_three(tmdb_logos, tvdb_logos, fanarttv_logos)
        artwork["keyart"] = order_three(tmdb_keyarts, tvdb_keyarts, fanarttv_cleararts)
        if fanarttv_discarts or tvdb_discarts or tmdb_discarts:
            artwork["discart"] = order_three(tmdb_discarts, tvdb_discarts, fanarttv_discarts)
        if fanarttv_banners or tvdb_banners or tmdb_banners:
            artwork["banner"] = order_three(tmdb_banners, tvdb_banners, fanarttv_banners)
        return artwork

    def get_moviecollection(self, collection_id):
        """Fetch full collection details including images."""
        response = self._get(
            TMDB_BASE_URL + f"/collection/{collection_id}",
            params={"api_key": self.api_key},
        )
        if not response:
            return None
        return response

    def get_fanarttv_artwork(self, tmdb_id=None, tvdb_id=None, mediatype="movie"):
        """Fetch extra artwork from fanart.tv if an API key is configured."""
        if self.addon is None:
            return {}
        try:
            from resources.lib.core.settings import get_fanarttv_api_key
        except (ImportError, ValueError, OSError):
            return {}
        api_key = get_fanarttv_api_key(self.addon)
        if not api_key:
            return {}
        try:
            if mediatype == "tv" and tvdb_id is not None:
                url = f"https://webservice.fanart.tv/v3/tv/{tvdb_id}"
            else:
                if tmdb_id is None:
                    return {}
                url = f"https://webservice.fanart.tv/v3/movies/{tmdb_id}"
            ok, body, _error = self.http.get(url, params={"api_key": api_key}, timeout=15)
            if not ok:
                return {}
            import json as _json

            data = _json.loads(body)
            return data if isinstance(data, dict) else {}
        except (ValueError, TypeError, OSError, requests.RequestException):
            return {}

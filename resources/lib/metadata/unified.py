"""
BDIX metadata.unified — MetadataClient (TMDB primary, TVDB fallback) + lookup_* helpers.

Extracted from resources/lib/metadata.py as part of the file/folder
reorganisation. No logic changes — pure structural split.
"""

try:
    import requests
except ImportError:  # pragma: no cover - Kodi provides script.module.requests
    requests = None

import xbmc

from resources.lib.core.telemetry import log, log_exception
from resources.lib.metadata.tmdb import TMDBClient
from resources.lib.metadata.tvdb import TVDBClient


class MetadataClient:
    """Unified metadata client with TMDB primary and TVDB fallback."""

    def __init__(self, language="en", search_language="", addon=None):
        self.tmdb = TMDBClient(language, search_language, addon=addon)
        self.tvdb = TVDBClient(language, search_language, addon=addon)

    def search_movie(self, title, year=None):
        """Search TMDB for a movie by title and optional year."""
        return self.tmdb.search_movie(title, year)

    def get_movie_details(self, tmdb_id):
        """Get movie details from TMDB, fall back to TVDB."""
        # Fetch TVDB details for artwork merge
        tvdb_details = None
        try:
            tvdb_details = self.tvdb.get_movie_details(tmdb_id)
        except (requests.RequestException, ValueError, OSError) as exc:
            log_exception("unified.get_movie_details.tvdb_fetch", exc, level=xbmc.LOGWARNING)
        details = self.tmdb.get_movie_details(
            tmdb_id,
            tvdb_artwork=tvdb_details.get("artwork") if tvdb_details else None,
        )
        if details:
            return details
        log(
            f"BDIX metadata: TMDB details failed for {tmdb_id}, trying TVDB",
            xbmc.LOGDEBUG,
        )
        return self.tvdb.get_movie_details(tmdb_id)

    def search_tvshow(self, title, year=None):
        """Search TMDB first, fall back to TVDB."""
        result = self.tmdb.search_tvshow(title, year)
        if result:
            return result
        log(
            f"BDIX metadata: TMDB TV search failed for {title}, trying TVDB",
            xbmc.LOGDEBUG,
        )
        return self.tvdb.search_tvshow(title, year)

    def find_tmdb_id(self, external_id, external_source="tvdb_id"):
        """Map an external ID to a TMDB ID via TMDB's Find endpoint."""
        return self.tmdb.find(external_id, external_source=external_source)

    def get_tv_details(self, tmdb_id=None, tvdb_id=None):
        """Get TV show details from TMDB (primary) with TVDB gap-fill fallback.

        Accepts either tmdb_id or tvdb_id. TMDB path uses tmdb_id;
        TVDB fills any missing fields (e.g. missing tvdb_id, poster, rating,
        genres) or acts as full fallback when TMDB returns nothing.
        """
        details = None
        if tmdb_id is not None:
            # Fetch TVDB details for artwork merge
            tvdb_details = None
            if tvdb_id is not None:
                try:
                    tvdb_details = self.tvdb.get_tv_details(tvdb_id)
                except (requests.RequestException, ValueError, OSError) as exc:
                    log_exception("unified.get_tv_details.tvdb_fetch", exc, level=xbmc.LOGWARNING)
            details = self.tmdb.get_tv_details(
                tmdb_id,
                tvdb_artwork=tvdb_details.get("artwork") if tvdb_details else None,
            )
            if details:
                # TMDB succeeded; fill any missing non-artwork fields from TVDB
                if tvdb_details:
                    try:
                        details = self._merge_tv_details(details, tvdb_details)
                    except (requests.RequestException, ValueError, OSError) as exc:
                        log_exception(
                            "unified.get_tv_details.tvdb_merge", exc, level=xbmc.LOGWARNING
                        )
                return details
            log(
                f"BDIX metadata: TMDB TV details failed for tmdb_id={tmdb_id}, trying TVDB",
                xbmc.LOGDEBUG,
            )
        if tvdb_id is not None:
            return self.tvdb.get_tv_details(tvdb_id)
        return None

    @staticmethod
    def _merge_tv_details(primary, fallback):
        """Merge fallback dict into primary, filling empty/missing fields.

        primary (TMDB) takes precedence; fallback (TVDB) only fills
        fields that are None, empty string, empty list, or empty dict.
        """
        merged = dict(primary)

        # Scalar string fields
        for field in (
            "poster_url",
            "backdrop_url",
            "plot",
            "tagline",
            "mpaa",
            "trailer",
        ):
            if not merged.get(field) and fallback.get(field):
                merged[field] = fallback[field]

        # Numeric fields
        for field in ("rating", "vote_count", "runtime", "seasons_count"):
            if merged.get(field) is None and fallback.get(field) is not None:
                merged[field] = fallback[field]

        # Anime flag: TMDB primary (1/0), TVDB fallback
        if (merged.get("anime") is None or merged.get("anime") == 0) and fallback.get("anime"):
            merged["anime"] = fallback["anime"]

        # Anime ID fields: any non-None value wins
        for field in ("anidb_id", "anilist_id", "mal_id"):
            if not merged.get(field) and fallback.get(field):
                merged[field] = fallback[field]

        # Year / premiered
        if not merged.get("year") and fallback.get("year"):
            merged["year"] = fallback["year"]
        if not merged.get("premiered") and fallback.get("premiered"):
            merged["premiered"] = fallback["premiered"]

        # List fields
        for field in ("genres", "studio", "country", "cast", "writers", "networks", "keywords"):
            if not merged.get(field) and fallback.get(field):
                merged[field] = fallback[field]

        # tvdb_id gap-fill
        if not merged.get("tvdb_id") and fallback.get("tvdb_id"):
            merged["tvdb_id"] = fallback["tvdb_id"]

        # uniqueids merge
        if not merged.get("uniqueids") and fallback.get("uniqueids"):
            merged["uniqueids"] = fallback["uniqueids"]
        elif merged.get("uniqueids") and fallback.get("uniqueids"):
            merged_ids = dict(merged["uniqueids"])
            for k, v in fallback["uniqueids"].items():
                if not merged_ids.get(k):
                    merged_ids[k] = v
            merged["uniqueids"] = merged_ids

        # collection
        if not merged.get("collection") and fallback.get("collection"):
            merged["collection"] = fallback["collection"]

        return merged

    def get_episode_details(self, tmdb_id=None, tvdb_id=None, season=None, episode=None):
        """Get episode details from TMDB (primary) with TVDB gap-fill fallback.

        Accepts either tmdb_id or tvdb_id for the show, plus season/episode.
        """
        details = None
        if tmdb_id is not None and season is not None and episode is not None:
            details = self.tmdb.get_episode_details(tmdb_id, season, episode)
            if details:
                # TMDB succeeded; fill any missing fields from TVDB
                if tvdb_id is not None:
                    try:
                        tvdb_details = self.tvdb.get_episode_details(tvdb_id, season, episode)
                        if tvdb_details:
                            details = self._merge_episode_details(details, tvdb_details)
                    except (requests.RequestException, ValueError, OSError) as exc:
                        log_exception(
                            "unified.get_episode_details.tvdb_merge", exc, level=xbmc.LOGWARNING
                        )
                return details
            log(
                f"BDIX metadata: TMDB episode lookup failed for tmdb_id={tmdb_id} S{season:02d}E{episode:02d}, trying TVDB",
                xbmc.LOGDEBUG,
            )
        if tvdb_id is not None and season is not None and episode is not None:
            return self.tvdb.get_episode_details(tvdb_id, season, episode)
        return None

    @staticmethod
    def _merge_episode_details(primary, fallback):
        """Merge fallback episode dict into primary, filling empty fields."""
        merged = dict(primary)
        for field in ("name", "overview", "air_date", "runtime", "still_path", "still_url"):
            if not merged.get(field) and fallback.get(field):
                merged[field] = fallback[field]
        for field in ("vote_average", "vote_count"):
            if merged.get(field) is None and fallback.get(field) is not None:
                merged[field] = fallback[field]
        if not merged.get("episode_type") and fallback.get("episode_type"):
            merged["episode_type"] = fallback["episode_type"]
        if not merged.get("uniqueids") and fallback.get("uniqueids"):
            merged["uniqueids"] = fallback["uniqueids"]
        return merged


# Convenience function for one-off lookups
def lookup_movie(title, year=None, language="en"):
    """Look up a movie by title and year. Returns metadata dict or None."""
    client = MetadataClient(language)
    result = client.search_movie(title, year)
    if not result:
        return None
    real_id = result.get("id")
    if not real_id:
        return result
    return client.get_movie_details(real_id)


def lookup_tvshow(title, year=None, language="en"):
    """Look up a TV show by title and year. Returns metadata dict or None."""
    client = MetadataClient(language)
    result = client.search_tvshow(title, year)
    if not result:
        return None
    real_id = result.get("id")
    if not real_id:
        return result
    return client.get_tv_details(tmdb_id=real_id)


def lookup_episode(tvdb_id=None, tmdb_id=None, season=None, episode=None, language="en"):
    """Look up an episode. Returns metadata dict or None."""
    client = MetadataClient(language)
    return client.get_episode_details(
        tmdb_id=tmdb_id, tvdb_id=tvdb_id, season=season, episode=episode
    )

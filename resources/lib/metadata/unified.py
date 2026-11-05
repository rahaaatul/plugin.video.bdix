"""
BDIX metadata.unified — MetadataClient (TMDB primary, TVDB fallback) + lookup_* helpers.

Extracted from resources/lib/metadata.py as part of the file/folder
reorganisation. No logic changes — pure structural split.
"""

import xbmc

from resources.lib.core.logger import log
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
        details = self.tmdb.get_movie_details(tmdb_id)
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

    def get_tv_details(self, tvdb_id):
        """Get TV show details from TMDB, fall back to TVDB."""
        details = self.tmdb.get_tv_details(tvdb_id)
        if details:
            return details
        log(
            f"BDIX metadata: TMDB TV details failed for {tvdb_id}, trying TVDB",
            xbmc.LOGDEBUG,
        )
        return self.tvdb.get_tv_details(tvdb_id)

    def get_episode_details(self, tvdb_id, season, episode):
        """Get episode details from TMDB, fall back to TVDB."""
        details = self.tmdb.get_episode_details(tvdb_id, season, episode)
        if details:
            return details
        log(
            f"BDIX metadata: TMDB episode lookup failed for {tvdb_id} S{season:02d}E{episode:02d}, trying TVDB",
            xbmc.LOGDEBUG,
        )
        return self.tvdb.get_episode_details(tvdb_id, season, episode)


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
    return client.get_tv_details(real_id)


def lookup_episode(tvdb_id, season, episode, language="en"):
    """Look up an episode. Returns metadata dict or None."""
    client = MetadataClient(language)
    return client.get_episode_details(tvdb_id, season, episode)

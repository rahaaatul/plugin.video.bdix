"""BDIX content consumption API.

Public interface for external plugins (a4ksubtitles, trakt, themoviedb helper)
to query the BDIX database for available movies/shows, source URLs, and search.

BDIXApi does not scan the filesystem for database files. Instead it wraps a
:class:`resources.lib.db.manager.DatabaseManager`, which is the single source of
truth for database file paths (per-year ``movies/{year}.db`` and
``shows/{year}.db`` under the Kodi temp dir).

Usage:
    from resources.lib.api import BDIXApi
    api = BDIXApi()  # or BDIXApi(db_manager) for an injected manager
    movies = api.list_media(type="movie", year=2024)
    sources = api.get_sources(media_id=123)
    results = api.search("inception")
"""


class BDIXApi:
    """Read-only content API over the BDIX databases."""

    def __init__(self, db_manager=None):
        if db_manager is None:
            from resources.lib.db.manager import DatabaseManager

            db_manager = DatabaseManager()
        self.db = db_manager

    def list_media(self, year=None, limit=100, title=None):
        """Return list of media dicts, optionally filtered by year and/or title.

        Filtering is pushed down to SQL (WHERE year=? / title LIKE ?) so
        the SQLite engine does the work and Python memory stays minimal.
        """
        return self.db.list_media(type="movie", title=title, year=year, limit=limit)

    def get_media(self, tmdb_id=None, tvdb_id=None, id=None):
        """Return a media dict (with embedded sources) by tmdb_id/tvdb_id/id."""
        return self.db.get_media(tmdb_id=tmdb_id, tvdb_id=tvdb_id, id=id, type="movie")

    def get_sources(self, media_id=None, url=None):
        """Return source dicts (server, path, url, quality).

        Exactly one of ``media_id`` or ``url`` must be provided.
        """
        if media_id is not None:
            return self.db.get_sources_for_media(media_id)

        if url is not None:
            return self.db.get_sources_by_url(url)

        raise ValueError("Either media_id or url must be provided")

    def search(self, query, limit=50):
        """Search media by title (case-insensitive substring via SQL LIKE)."""
        return self.db.list_media(type="movie", title=query, limit=limit)


__all__ = ["BDIXApi"]

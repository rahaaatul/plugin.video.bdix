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
    movies = api.list_movies(year=2024)
    sources = api.get_sources(movie_id=123)
    results = api.search("inception")
"""


class BDIXApi:
    """Read-only content API over the BDIX databases."""

    def __init__(self, db_manager=None):
        if db_manager is None:
            from resources.lib.db.manager import DatabaseManager

            db_manager = DatabaseManager()
        self.db = db_manager

    def list_movies(self, year=None, limit=100, title=None):
        """Return list of movie dicts, optionally filtered by year and/or title.

        Filtering is pushed down to SQL (WHERE year=? / title LIKE ?) so
        the SQLite engine does the work and Python memory stays minimal.
        """
        return self.db.list_movies(title=title, year=year, limit=limit)

    def get_movie(self, tmdb_id=None, tvdb_id=None, id=None):
        """Return a movie dict (with embedded sources) by tmdb_id/tvdb_id/id."""
        return self.db.get_movie(tmdb_id=tmdb_id, tvdb_id=tvdb_id, id=id)

    def get_sources(self, movie_id=None, url=None):
        """Return source dicts (server, path, url, quality).

        Exactly one of ``movie_id`` or ``url`` must be provided.
        """
        if movie_id is not None:
            return self.db.get_sources_for_movie(movie_id)

        if url is not None:
            return self.db.get_sources_by_url(url)

        raise ValueError("Either movie_id or url must be provided")

    def search(self, query, limit=50):
        """Search movies by title (case-insensitive substring via SQL LIKE)."""
        return self.db.list_movies(title=query, limit=limit)


__all__ = ["BDIXApi"]

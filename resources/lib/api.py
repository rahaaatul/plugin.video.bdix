"""BDIX content consumption API.

Public interface for external plugins (a4ksubtitles, trakt, themoviedb helper)
to query the BDIX database for available movies/shows, source URLs, and search.

Usage:
    from resources.lib.api import BDIXApi
    api = BDIXApi()
    movies = api.list_movies(year=2024)
    sources = api.get_sources(movie_id=123)
    results = api.search("inception")
"""

import os
import sqlite3

_DB_PATH = None


def _default_db_path():
    global _DB_PATH
    if _DB_PATH is None:
        try:
            import xbmc
            import xbmcaddon
            addon = xbmcaddon.Addon()
            profile = xbmc.translatePath(addon.getAddonInfo("profile"))
            _DB_PATH = os.path.join(profile, "bdix.db")
        except Exception:
            _DB_PATH = os.path.join(os.path.expanduser("~"), ".bdix", "bdix.db")
    return _DB_PATH


class BDIXApi:
    """Read-only content API over the BDIX SQLite databases."""

    def __init__(self, db_path=None):
        self.db_path = db_path or _default_db_path()

    def _connect(self, db_name):
        path = os.path.join(os.path.dirname(self.db_path), db_name)
        if not os.path.exists(path):
            return None
        try:
            return sqlite3.connect(path)
        except sqlite3.Error:
            return None

    def list_movies(self, year=None, limit=100):
        """Return list of movie dicts, optionally filtered by year."""
        results = []
        # Movies are stored per-year DBs; scan directory for movie DBs
        base_dir = os.path.dirname(self.db_path)
        for fname in os.listdir(base_dir) if os.path.isdir(base_dir) else []:
            if not fname.startswith("movies_") or not fname.endswith(".db"):
                continue
            if year is not None and f"_{year}.db" not in fname:
                continue
            conn = self._connect(fname)
            if conn is None:
                continue
            try:
                cur = conn.cursor()
                cur.execute(
                    "SELECT id, tmdb_id, title, year, poster_url, rating FROM movies LIMIT ?",
                    (limit,),
                )
                for row in cur.fetchall():
                    results.append({
                        "id": row[0],
                        "tmdb_id": row[1],
                        "title": row[2],
                        "year": row[3],
                        "poster_url": row[4],
                        "rating": row[5],
                    })
            except sqlite3.Error:
                pass
            finally:
                conn.close()
            if len(results) >= limit:
                break
        return results[:limit]

    def get_sources(self, movie_id=None, url=None):
        """Return source URLs for a movie."""
        results = []
        base_dir = os.path.dirname(self.db_path)
        for fname in (os.listdir(base_dir) if os.path.isdir(base_dir) else []):
            if not fname.startswith("movies_") or not fname.endswith(".db"):
                continue
            conn = self._connect(fname)
            if conn is None:
                continue
            try:
                cur = conn.cursor()
                if movie_id is not None:
                    cur.execute(
                        "SELECT server, path, url, quality FROM sources WHERE movie_id=?",
                        (movie_id,),
                    )
                elif url is not None:
                    cur.execute(
                        "SELECT server, path, url, quality FROM sources WHERE url=?",
                        (url,),
                    )
                else:
                    return results
                for row in cur.fetchall():
                    results.append({
                        "server": row[0],
                        "path": row[1],
                        "url": row[2],
                        "quality": row[3],
                    })
            except sqlite3.Error:
                pass
            finally:
                conn.close()
        return results

    def search(self, query, limit=50):
        """Search movies by title (case-insensitive substring)."""
        results = []
        base_dir = os.path.dirname(self.db_path)
        for fname in (os.listdir(base_dir) if os.path.isdir(base_dir) else []):
            if not fname.startswith("movies_") or not fname.endswith(".db"):
                continue
            conn = self._connect(fname)
            if conn is None:
                continue
            try:
                cur = conn.cursor()
                cur.execute(
                    "SELECT id, tmdb_id, title, year, poster_url, rating FROM movies WHERE title LIKE ? LIMIT ?",
                    (f"%{query}%", limit),
                )
                for row in cur.fetchall():
                    results.append({
                        "id": row[0],
                        "tmdb_id": row[1],
                        "title": row[2],
                        "year": row[3],
                        "poster_url": row[4],
                        "rating": row[5],
                    })
            except sqlite3.Error:
                pass
            finally:
                conn.close()
            if len(results) >= limit:
                break
        return results[:limit]


__all__ = ["BDIXApi"]

"""
BDIX db.manager — DatabaseManager: per-year multi-DB coordinator.

Manages per-year SQLite databases for movies and TV shows under the Kodi
temp dir. Opens databases lazily and caches them. Provides a unified API
for reading/writing across all year databases.

Extracted from resources/lib/database.py as part of the file/folder
reorganisation. No logic changes — pure structural split.
"""

import sqlite3
import threading
import xbmc
import xbmcvfs
from pathlib import Path

from resources.lib.db.movies import MovieDatabase
from resources.lib.db.shows import ShowDatabase


class DatabaseManager:
    """
    Manages per-year SQLite databases for movies and TV shows.

    Layout under Kodi temp dir:
        special://temp/plugin.video.bdix/
            movies/
                2026.db
                2025.db
                ...
            shows/
                2026.db
                2025.db
                ...

    Opens databases lazily and caches them.  Provides a unified API for
    reading/writing across all year databases.
    """

    def __init__(self, base_dir=None):
        if base_dir is None:
            base_dir = xbmcvfs.translatePath("special://temp/plugin.video.bdix")
        self.base_dir = base_dir
        self.movies_dir = str(Path(base_dir) / "movies")
        self.shows_dir = str(Path(base_dir) / "shows")
        self._movie_dbs = {}  # year -> MovieDatabase
        self._show_dbs = {}  # year -> ShowDatabase
        self._lock = threading.Lock()

    def _ensure_dirs(self):
        for d in (self.movies_dir, self.shows_dir):
            try:
                Path(d).mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                xbmc.log(
                    f"BDIX DBManager: could not create dir {d}: {exc}",
                    xbmc.LOGWARNING,
                )

    def _movie_db_path(self, year):
        return str(Path(self.movies_dir) / f"{year}.db")

    def _show_db_path(self, year):
        return str(Path(self.shows_dir) / f"{year}.db")

    def _scan_existing_dbs(self):
        """Scan existing .db files and return (movie_years, show_years)."""
        movie_years = []
        show_years = []
        try:
            if Path(self.movies_dir).is_dir():
                files = [f.name for f in Path(self.movies_dir).iterdir()]
                for fname in files:
                    if fname.endswith(".db"):
                        try:
                            year = int(fname[:-3])
                            movie_years.append(year)
                        except ValueError:
                            pass
        except OSError as exc:
            xbmc.log(
                f"BDIX DBManager: could not scan movies dir {self.movies_dir}: {exc}",
                xbmc.LOGWARNING,
            )
        try:
            if Path(self.shows_dir).is_dir():
                files = [f.name for f in Path(self.shows_dir).iterdir()]
                for fname in files:
                    if fname.endswith(".db"):
                        try:
                            year = int(fname[:-3])
                            show_years.append(year)
                        except ValueError:
                            pass
        except OSError as exc:
            xbmc.log(
                f"BDIX DBManager: could not scan shows dir {self.shows_dir}: {exc}",
                xbmc.LOGWARNING,
            )
        return movie_years, show_years

    def get_movie_db(self, year):
        """Get (creating if needed) the MovieDatabase for a given year.

        Thread-safe: callers on multiple threads (e.g. background indexing
        and the UI browse) may request the same year DB concurrently.
        """
        with self._lock:
            if year not in self._movie_dbs:
                self._movie_dbs[year] = MovieDatabase(self._movie_db_path(year))
            return self._movie_dbs[year]

    def get_show_db(self, year):
        """Get (creating if needed) the ShowDatabase for a given year.

        Thread-safe: callers on multiple threads (e.g. background indexing
        and the UI browse) may request the same year DB concurrently.
        """
        with self._lock:
            if year not in self._show_dbs:
                self._show_dbs[year] = ShowDatabase(self._show_db_path(year))
            return self._show_dbs[year]

    def close_all(self):
        """Close all open database connections."""
        for db in self._movie_dbs.values():
            try:
                db.close()
            except sqlite3.Error as exc:
                xbmc.log(
                    f"BDIX DBManager: close movie db failed: {exc}",
                    xbmc.LOGWARNING,
                )
        self._movie_dbs.clear()
        for db in self._show_dbs.values():
            try:
                db.close()
            except sqlite3.Error as exc:
                xbmc.log(
                    f"BDIX DBManager: close show db failed: {exc}",
                    xbmc.LOGWARNING,
                )
        self._show_dbs.clear()

    # --- Movie operations across all years ---

    def list_movies(self, title=None, year=None, limit=None):
        """Return movies from all year databases, optionally filtered.

        ``title`` is matched with a SQL ``LIKE`` (case-insensitive on
        SQLite's default ASCII collation) and ``year`` restricts to that
        year's shard.  Filtering happens in SQL to keep Python memory
        allocation minimal on low-power Kodi hardware.
        """
        self._ensure_dirs()
        results = []
        movie_years, _ = self._scan_existing_dbs()
        if year is not None:
            movie_years = [y for y in movie_years if y == year]
        for y in sorted(movie_years):
            try:
                db = self.get_movie_db(y)
                results.extend(db.list_movies(title=title, year=year, limit=limit))
            except sqlite3.Error as exc:
                xbmc.log(
                    f"BDIX DBManager: list_movies failed for year {y}: {exc}",
                    xbmc.LOGWARNING,
                )
        if limit is not None:
            results = results[:limit]
        return results

    def get_movie(self, tmdb_id=None, tvdb_id=None, id=None):
        """Find a movie by tmdb_id, then tvdb_id, then id across all year databases."""
        self._ensure_dirs()
        movie_years, _ = self._scan_existing_dbs()
        for year in sorted(movie_years):
            try:
                db = self.get_movie_db(year)
                result = db.get_movie(tmdb_id=tmdb_id, tvdb_id=tvdb_id, id=id)
                if result is not None:
                    return result
            except sqlite3.Error as exc:
                xbmc.log(
                    f"BDIX DBManager: get_movie failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return None

    def get_scanned_folder(self, folder_path, server):
        """Return scanned folder record dict or None."""
        self._ensure_dirs()
        with self._lock:
            db = self.get_movie_db(0)
            return db.get_scanned_folder(folder_path, server)

    def upsert_scanned_folder(self, folder_path, folder_type, file_count, server):
        """Upsert a scanned folder record."""
        self._ensure_dirs()
        with self._lock:
            db = self.get_movie_db(0)
            return db.upsert_scanned_folder(
                folder_path, folder_type, file_count, server
            )

    def upsert_movie(self, tmdb_id=None, tvdb_id=None, year=None, **kwargs):
        """Upsert a movie into the database for its year."""
        self._ensure_dirs()
        db = self.get_movie_db(year)
        return db.upsert_movie(
            tmdb_id=tmdb_id, tvdb_id=tvdb_id, year=year, **kwargs
        )

    def add_source(self, movie_id, year, server, path, url, quality=None):
        """Add a source to the movie database for its year."""
        self._ensure_dirs()
        db = self.get_movie_db(year)
        return db.add_source(
            movie_id=movie_id, server=server, path=path, url=url, quality=quality
        )

    def get_all_movie_sources(self):
        """Return all movie sources from all year databases."""
        self._ensure_dirs()
        results = []
        movie_years, _ = self._scan_existing_dbs()
        for year in sorted(movie_years):
            try:
                db = self.get_movie_db(year)
                results.extend(db.get_all_movie_sources())
            except sqlite3.Error as exc:
                xbmc.log(
                    f"BDIX DBManager: get_all_movie_sources failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return results

    def get_sources_for_movie(self, movie_id):
        """Return all sources (server, path, url, quality) for a movie across years."""
        self._ensure_dirs()
        results = []
        movie_years, _ = self._scan_existing_dbs()
        for year in sorted(movie_years):
            try:
                db = self.get_movie_db(year)
                results.extend(db.get_sources_for_movie(movie_id))
            except sqlite3.Error as exc:
                xbmc.log(
                    f"BDIX DBManager: get_sources_for_movie failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return results

    def get_sources_by_url(self, url):
        """Return sources (server, path, url, quality) matching a URL across years."""
        self._ensure_dirs()
        results = []
        movie_years, _ = self._scan_existing_dbs()
        for year in sorted(movie_years):
            try:
                db = self.get_movie_db(year)
                results.extend(db.get_sources_by_url(url))
            except sqlite3.Error as exc:
                xbmc.log(
                    f"BDIX DBManager: get_sources_by_url failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return results

    def update_movie_source_url(self, old_url, new_url):
        """Update a source URL across all movie year databases."""
        self._ensure_dirs()
        total = 0
        movie_years, _ = self._scan_existing_dbs()
        for year in sorted(movie_years):
            try:
                db = self.get_movie_db(year)
                total += db.update_source_url(old_url, new_url)
            except sqlite3.Error as exc:
                xbmc.log(
                    f"BDIX DBManager: update_movie_source_url failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return total

    # --- TV show operations across all years ---

    def list_tvshows(self):
        """Return all TV shows from all year databases."""
        self._ensure_dirs()
        results = []
        _, show_years = self._scan_existing_dbs()
        for year in sorted(show_years):
            try:
                db = self.get_show_db(year)
                results.extend(db.list_tvshows())
            except sqlite3.Error as exc:
                xbmc.log(
                    f"BDIX DBManager: list_tvshows failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return results

    def get_tvshow(self, tmdb_id=None, tvdb_id=None, id=None):
        """Find a TV show by tmdb_id, then tvdb_id, then id across all year databases."""
        self._ensure_dirs()
        _, show_years = self._scan_existing_dbs()
        for year in sorted(show_years):
            try:
                db = self.get_show_db(year)
                result = db.get_tvshow(tmdb_id=tmdb_id, tvdb_id=tvdb_id, id=id)
                if result is not None:
                    return result
            except sqlite3.Error as exc:
                xbmc.log(
                    f"BDIX DBManager: get_tvshow failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return None

    def upsert_tvshow(self, tmdb_id=None, tvdb_id=None, year=None, **kwargs):
        """Upsert a TV show into the database for its year."""
        self._ensure_dirs()
        db = self.get_show_db(year)
        return db.upsert_tvshow(
            tmdb_id=tmdb_id, tvdb_id=tvdb_id, year=year, **kwargs
        )

    def list_seasons(self, show_id):
        """Return all seasons for a show across all year databases."""
        self._ensure_dirs()
        results = []
        _, show_years = self._scan_existing_dbs()
        for year in sorted(show_years):
            try:
                db = self.get_show_db(year)
                results.extend(db.list_seasons(show_id))
            except sqlite3.Error as exc:
                xbmc.log(
                    f"BDIX DBManager: list_seasons failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return results

    def upsert_season(self, show_id, year, season, **kwargs):
        """Upsert a season into the database for its year."""
        self._ensure_dirs()
        db = self.get_show_db(year)
        return db.upsert_season(show_id=show_id, season=season, **kwargs)

    def list_episodes(self, show_id, season):
        """Return all episodes for a season across all year databases."""
        self._ensure_dirs()
        results = []
        _, show_years = self._scan_existing_dbs()
        for year in sorted(show_years):
            try:
                db = self.get_show_db(year)
                results.extend(db.list_episodes(show_id, season))
            except sqlite3.Error as exc:
                xbmc.log(
                    f"BDIX DBManager: list_episodes failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return results

    def upsert_episode(self, show_id, year, season, episode, **kwargs):
        """Upsert an episode into the database for its year."""
        self._ensure_dirs()
        db = self.get_show_db(year)
        return db.upsert_episode(
            show_id=show_id,
            season=season,
            episode=episode,
            **kwargs,
        )

    def get_episode(self, show_id, season, episode):
        """Find an episode by show_id/season/episode across all years."""
        self._ensure_dirs()
        _, show_years = self._scan_existing_dbs()
        for year in sorted(show_years):
            try:
                db = self.get_show_db(year)
                result = db.get_episode(show_id, season, episode)
                if result is not None:
                    return result
            except sqlite3.Error as exc:
                xbmc.log(
                    f"BDIX DBManager: get_episode({show_id}/{season}/{episode}) failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return None

    def get_all_tv_sources(self):
        """Return all TV episode sources from all year databases."""
        self._ensure_dirs()
        results = []
        _, show_years = self._scan_existing_dbs()
        for year in sorted(show_years):
            try:
                db = self.get_show_db(year)
                results.extend(db.get_all_tv_sources())
            except sqlite3.Error as exc:
                xbmc.log(
                    f"BDIX DBManager: get_all_tv_sources failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return results

    def update_tv_source_url(self, old_url, new_url):
        """Update a source URL across all TV year databases."""
        self._ensure_dirs()
        total = 0
        _, show_years = self._scan_existing_dbs()
        for year in sorted(show_years):
            try:
                db = self.get_show_db(year)
                total += db.update_source_url(old_url, new_url)
            except sqlite3.Error as exc:
                xbmc.log(
                    f"BDIX DBManager: update_tv_source_url failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return total

    def update_source_url(self, old_url, new_url):
        """Update a source URL in both movies and TV databases."""
        return self.update_movie_source_url(
            old_url, new_url
        ) + self.update_tv_source_url(old_url, new_url)

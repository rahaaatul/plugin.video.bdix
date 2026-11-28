"""
BDIX db.manager — DatabaseManager: per-year multi-DB coordinator.

Manages per-year SQLite databases under the Kodi temp dir. Opens databases
lazily and caches them. Provides a unified API for reading/writing across
all year databases for both movies and TV shows.

Layout under Kodi temp dir:
    special://temp/plugin.video.bdix/
        2026.db
        2025.db
        ...

Opens databases lazily and caches them. Provides a unified API for
reading/writing across all year databases.
"""

import sqlite3
import threading
import xbmc
import xbmcvfs
from pathlib import Path

from resources.lib.core.telemetry import log
from resources.lib.db.media import MediaDatabase


class DatabaseManager:
    """
    Manages per-year SQLite databases for movies and TV shows.

    Layout under Kodi temp dir:
        special://temp/plugin.video.bdix/
            2026.db
            2025.db
            ...

    Opens databases lazily and caches them. Provides a unified API for
    reading/writing across all year databases.
    """

    def __init__(self, base_dir=None):
        if base_dir is None:
            base_dir = xbmcvfs.translatePath("special://temp/plugin.video.bdix")
        self.base_dir = base_dir
        self.dbs_dir = str(Path(base_dir))
        self._dbs = {}  # year -> MediaDatabase
        self._lock = threading.Lock()

    def _ensure_dirs(self):
        try:
            Path(self.dbs_dir).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            log(
                f"BDIX DBManager: could not create dir {self.dbs_dir}: {exc}",
                xbmc.LOGWARNING,
            )

    def _db_path(self, year):
        return str(Path(self.dbs_dir) / f"{year}.db")

    def _scan_existing_dbs(self):
        """Scan existing .db files and return list of years."""
        years = []
        try:
            if Path(self.dbs_dir).is_dir():
                files = [f.name for f in Path(self.dbs_dir).iterdir()]
                for fname in files:
                    if fname.endswith(".db"):
                        try:
                            year = int(fname[:-3])
                            years.append(year)
                        except ValueError:
                            pass
        except OSError as exc:
            log(
                f"BDIX DBManager: could not scan dbs dir {self.dbs_dir}: {exc}",
                xbmc.LOGWARNING,
            )
        return years

    def get_db(self, year):
        """Get (creating if needed) the MediaDatabase for a given year.

        Thread-safe: callers on multiple threads (e.g. background indexing
        and the UI browse) may request the same year DB concurrently.
        """
        with self._lock:
            if year not in self._dbs:
                self._dbs[year] = MediaDatabase(self._db_path(year))
            return self._dbs[year]

    def close_all(self):
        """Close all open database connections."""
        for db in self._dbs.values():
            try:
                db.close()
            except sqlite3.Error as exc:
                log(
                    f"BDIX DBManager: close db failed: {exc}",
                    xbmc.LOGWARNING,
                )
        self._dbs.clear()

    # --- Media operations across all years ---

    def list_media(self, title=None, year=None, limit=None, type=None):
        """Return media items from all year databases, optionally filtered.

        ``title`` is matched with a SQL ``LIKE`` (case-insensitive on
        SQLite's default ASCII collation) and ``year`` restricts to that
        year's shard.  Filtering happens in SQL to keep Python memory
        allocation minimal on low-power Kodi hardware.
        """
        self._ensure_dirs()
        results = []
        years = self._scan_existing_dbs()
        if year is not None:
            years = [y for y in years if y == year]
        for y in sorted(years):
            try:
                db = self.get_db(y)
                results.extend(db.list_media(type=type, title=title, year=year, limit=limit))
            except sqlite3.Error as exc:
                log(
                    f"BDIX DBManager: list_media failed for year {y}: {exc}",
                    xbmc.LOGWARNING,
                )
        if limit is not None:
            results = results[:limit]
        return results

    def get_media(self, tmdb_id=None, tvdb_id=None, id=None, type=None):
        """Find a media item by tmdb_id, then tvdb_id, then id across all year databases."""
        self._ensure_dirs()
        years = self._scan_existing_dbs()
        for year in sorted(years):
            try:
                db = self.get_db(year)
                result = db.get_media(tmdb_id=tmdb_id, tvdb_id=tvdb_id, id=id, type=type)
                if result is not None:
                    return result
            except sqlite3.Error as exc:
                log(
                    f"BDIX DBManager: get_media failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return None

    def get_scanned_folder(self, folder_path, server):
        """Return scanned folder record dict or None."""
        self._ensure_dirs()
        with self._lock:
            db = self.get_db(0)
            return db.get_scanned_folder(folder_path, server)

    def upsert_scanned_folder(self, folder_path, folder_type, file_count, server):
        """Upsert a scanned folder record."""
        self._ensure_dirs()
        with self._lock:
            db = self.get_db(0)
            return db.upsert_scanned_folder(folder_path, folder_type, file_count, server)

    def upsert_media(self, tmdb_id=None, tvdb_id=None, year=None, type=None, **kwargs):
        """Upsert a media item into the database for its year."""
        self._ensure_dirs()
        db = self.get_db(year)
        return db.upsert_media(tmdb_id=tmdb_id, tvdb_id=tvdb_id, type=type, year=year, **kwargs)

    def add_source(self, media_id, year, server, path, url, quality=None):
        """Add a source to the database for its year."""
        self._ensure_dirs()
        db = self.get_db(year)
        return db.add_source(media_id=media_id, server=server, path=path, url=url, quality=quality)

    def get_all_media_sources(self):
        """Return all media sources from all year databases."""
        self._ensure_dirs()
        results = []
        years = self._scan_existing_dbs()
        for year in sorted(years):
            try:
                db = self.get_db(year)
                results.extend(db.get_all_media_sources())
            except sqlite3.Error as exc:
                log(
                    f"BDIX DBManager: get_all_media_sources failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return results

    def get_sources_for_media(self, media_id):
        """Return all sources (server, path, url, quality) for media across years."""
        self._ensure_dirs()
        results = []
        years = self._scan_existing_dbs()
        for year in sorted(years):
            try:
                db = self.get_db(year)
                results.extend(db.get_sources_for_media(media_id))
            except sqlite3.Error as exc:
                log(
                    f"BDIX DBManager: get_sources_for_media failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return results

    def get_sources_by_url(self, url):
        """Return sources (server, path, url, quality) matching a URL across years."""
        self._ensure_dirs()
        results = []
        years = self._scan_existing_dbs()
        for year in sorted(years):
            try:
                db = self.get_db(year)
                results.extend(db.get_sources_by_url(url))
            except sqlite3.Error as exc:
                log(
                    f"BDIX DBManager: get_sources_by_url failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return results

    def update_source_url(self, old_url, new_url):
        """Update a source URL across all year databases."""
        self._ensure_dirs()
        total = 0
        years = self._scan_existing_dbs()
        for year in sorted(years):
            try:
                db = self.get_db(year)
                total += db.update_source_url(old_url, new_url)
            except sqlite3.Error as exc:
                log(
                    f"BDIX DBManager: update_source_url failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return total

    # --- TV show operations across all years ---

    def list_tvshows(self):
        """Return all TV shows from all year databases."""
        return self.list_media(type="show")

    def get_tvshow(self, tmdb_id=None, tvdb_id=None, id=None):
        """Find a TV show by tmdb_id, then tvdb_id, then id across all year databases."""
        return self.get_media(tmdb_id=tmdb_id, tvdb_id=tvdb_id, id=id, type="show")

    def upsert_tvshow(self, tmdb_id=None, tvdb_id=None, year=None, **kwargs):
        """Upsert a TV show into the database for its year."""
        self._ensure_dirs()
        db = self.get_db(year)
        return db.upsert_media(tmdb_id=tmdb_id, tvdb_id=tvdb_id, type="show", year=year, **kwargs)

    def list_seasons(self, media_id):
        """Return all seasons for a show across all year databases."""
        self._ensure_dirs()
        results = []
        years = self._scan_existing_dbs()
        for year in sorted(years):
            try:
                db = self.get_db(year)
                results.extend(db.list_seasons(media_id))
            except sqlite3.Error as exc:
                log(
                    f"BDIX DBManager: list_seasons failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return results

    def upsert_season(self, media_id, year, season, **kwargs):
        """Upsert a season into the database for its year."""
        self._ensure_dirs()
        db = self.get_db(year)
        return db.upsert_season(media_id=media_id, season=season, **kwargs)

    def list_episodes(self, media_id, season):
        """Return all episodes for a season across all year databases."""
        self._ensure_dirs()
        results = []
        years = self._scan_existing_dbs()
        for year in sorted(years):
            try:
                db = self.get_db(year)
                results.extend(db.list_episodes(media_id, season))
            except sqlite3.Error as exc:
                log(
                    f"BDIX DBManager: list_episodes failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return results

    def upsert_episode(self, media_id, year, season, episode, **kwargs):
        """Upsert an episode into the database for its year."""
        self._ensure_dirs()
        db = self.get_db(year)
        return db.upsert_episode(
            media_id=media_id,
            season=season,
            episode=episode,
            **kwargs,
        )

    def get_episode(self, media_id, season, episode):
        """Find an episode by media_id/season/episode across all years."""
        self._ensure_dirs()
        years = self._scan_existing_dbs()
        for year in sorted(years):
            try:
                db = self.get_db(year)
                result = db.get_episode(media_id, season, episode)
                if result is not None:
                    return result
            except sqlite3.Error as exc:
                log(
                    f"BDIX DBManager: get_episode({media_id}/{season}/{episode}) failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return None

    def get_all_tv_sources(self):
        """Return all TV episode sources from all year databases."""
        self._ensure_dirs()
        results = []
        years = self._scan_existing_dbs()
        for year in sorted(years):
            try:
                db = self.get_db(year)
                results.extend(db.get_all_tv_sources())
            except sqlite3.Error as exc:
                log(
                    f"BDIX DBManager: get_all_tv_sources failed for year {year}: {exc}",
                    xbmc.LOGWARNING,
                )
        return results

    def update_tv_source_url(self, old_url, new_url):
        """Update a source URL across all TV year databases."""
        return self.update_source_url(old_url, new_url)

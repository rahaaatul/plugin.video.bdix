"""
BDIX db.movies — MovieDatabase: SQLite store for scraped movies.

Extracted from resources/lib/database.py as part of the file/folder
reorganisation. No logic changes — pure structural split.
"""

import sqlite3

from resources.lib.db.base import QUALITY_RANK, _BaseDB


class MovieDatabase(_BaseDB):
    """SQLite store for scraped movies."""

    def _create_schema(self):
        cur = self.connection.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS movies (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                tmdb_id    INTEGER,
                tvdb_id    INTEGER,
                title          TEXT NOT NULL,
                original_title TEXT,
                year           INTEGER,
                poster         TEXT,
                poster_url     TEXT,
                backdrop_url   TEXT,
                plot           TEXT,
                tagline        TEXT,
                rating         REAL,
                vote_count     INTEGER,
                genres         TEXT,
                studio         TEXT,
                country        TEXT,
                runtime        INTEGER,
                premiered      TEXT,
                mpaa           TEXT,
                trailer        TEXT,
                artwork        TEXT,
                collection     TEXT,
                cast           TEXT,
                writers        TEXT,
                directors      TEXT,
                ratings          TEXT,
                uniqueids      TEXT,
                anime          INTEGER DEFAULT 0,
                anidb_id       TEXT,
                anilist_id     TEXT,
                mal_id         TEXT,
                updated        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        # Migration for existing databases: add id/tmdb_id/tvdb_id columns
        # (SQLite cannot add a PRIMARY KEY via ALTER TABLE, so id has no
        #  PK constraint on pre-existing DBs — app uses Python-side dedup.)
        for col_def in (
            "ALTER TABLE movies ADD COLUMN id INTEGER",
            "ALTER TABLE movies ADD COLUMN tmdb_id INTEGER",
            "ALTER TABLE movies ADD COLUMN tvdb_id INTEGER",
            "ALTER TABLE movies ADD COLUMN anime INTEGER DEFAULT 0",
            "ALTER TABLE movies ADD COLUMN anidb_id TEXT",
            "ALTER TABLE movies ADD COLUMN anilist_id TEXT",
            "ALTER TABLE movies ADD COLUMN mal_id TEXT",
            "ALTER TABLE movies ADD COLUMN writers TEXT",
            "ALTER TABLE movies ADD COLUMN directors TEXT",
            "ALTER TABLE movies ADD COLUMN ratings TEXT",
        ):
            try:
                cur.execute(col_def)
            except sqlite3.OperationalError:
                pass
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS sources (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                movie_id  INTEGER,
                tmdb_id   INTEGER,
                server    TEXT NOT NULL,
                path      TEXT NOT NULL,
                url       TEXT NOT NULL,
                quality   TEXT,
                rank      INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (movie_id) REFERENCES movies(id) ON DELETE CASCADE
            )
            """
        )
        cur.execute("CREATE INDEX IF NOT EXISTS idx_sources_movie_id ON sources(movie_id)")
        # Cross-run dedup: unique by absolute url (best-effort; dedup existing rows first)
        try:
            cur.execute("DELETE FROM sources WHERE id NOT IN (SELECT MIN(id) FROM sources GROUP BY url)")
            cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_sources_url ON sources(url)")
        except sqlite3.OperationalError:
            pass
        cur.execute("CREATE INDEX IF NOT EXISTS idx_sources_tmdb ON sources(tmdb_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_sources_rank ON sources(tmdb_id, rank DESC)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_movies_tmdb_id ON movies(tmdb_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_movies_tvdb_id ON movies(tvdb_id)")
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS scanned_folders (
                folder_path TEXT NOT NULL,
                folder_type TEXT NOT NULL,
                file_count INTEGER NOT NULL DEFAULT 0,
                server TEXT NOT NULL,
                updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (folder_path, server)
            )
            """
        )
        self.connection.commit()

    # --- movies ---
    def upsert_movie(
        self,
        id=None,
        tmdb_id=None,
        tvdb_id=None,
        title=None,
        year=None,
        poster=None,
        plot=None,
        original_title=None,
        poster_url=None,
        backdrop_url=None,
        tagline=None,
        rating=None,
        vote_count=None,
        genres=None,
        studio=None,
        country=None,
        runtime=None,
        premiered=None,
        mpaa=None,
        trailer=None,
        artwork=None,
        collection=None,
        cast=None,
        writers=None,
        directors=None,
        ratings=None,
        uniqueids=None,
        anime=None,
        anidb_id=None,
        anilist_id=None,
        mal_id=None,
    ):
        cur = self.connection.cursor()
        columns = []
        values = []

        def _add(col, val):
            columns.append(col)
            values.append(val)

        _add("tmdb_id", tmdb_id)
        _add("tvdb_id", tvdb_id)
        _add("title", title)
        _add("original_title", original_title)
        _add("year", year)
        _add("poster", poster)
        _add("poster_url", poster_url)
        _add("backdrop_url", backdrop_url)
        _add("plot", plot)
        _add("tagline", tagline)
        _add("rating", rating)
        _add("vote_count", vote_count)
        _add("genres", genres)
        _add("studio", studio)
        _add("country", country)
        _add("runtime", runtime)
        _add("premiered", premiered)
        _add("mpaa", mpaa)
        _add("trailer", trailer)
        _add("artwork", artwork)
        _add("collection", collection)
        _add("cast", cast)
        _add("writers", writers)
        _add("directors", directors)
        _add("ratings", ratings)
        _add("uniqueids", uniqueids)
        _add("anime", anime)
        _add("anidb_id", anidb_id)
        _add("anilist_id", anilist_id)
        _add("mal_id", mal_id)
        _add("updated", "CURRENT_TIMESTAMP")

        existing_id = None
        if id is not None:
            cur.execute("SELECT id FROM movies WHERE id=?", (id,))
            row = cur.fetchone()
            if row:
                existing_id = row["id"]
        elif tmdb_id is not None:
            cur.execute("SELECT id FROM movies WHERE tmdb_id=?", (tmdb_id,))
            row = cur.fetchone()
            if row:
                existing_id = row["id"]
        elif tvdb_id is not None:
            cur.execute("SELECT id FROM movies WHERE tvdb_id=?", (tvdb_id,))
            row = cur.fetchone()
            if row:
                existing_id = row["id"]

        if existing_id is not None:
            update_cols = [c for c in columns if c != "updated"]
            update_vals = [v for c, v in zip(columns, values) if c != "updated"]
            set_clause = ", ".join(f"{c} = ?" for c in update_cols)
            cur.execute(
                f"""
                UPDATE movies SET {set_clause}, updated = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                tuple(update_vals) + (existing_id,),
            )
            self.connection.commit()
            return existing_id

        col_list = ", ".join(columns)
        placeholders = ", ".join("?" for _ in columns)
        cur.execute(
            f"""
            INSERT INTO movies ({col_list})
            VALUES ({placeholders})
            """,
            tuple(values),
        )
        self.connection.commit()
        return cur.lastrowid

    def get_movie(self, tmdb_id=None, tvdb_id=None, id=None):
        """Look up a movie by tmdb_id, then tvdb_id, then id."""
        cur = self.connection.cursor()

        lookup_value = None
        lookup_column = None
        if tmdb_id is not None:
            lookup_column = "tmdb_id"
            lookup_value = tmdb_id
        elif tvdb_id is not None:
            lookup_column = "tvdb_id"
            lookup_value = tvdb_id
        elif id is not None:
            lookup_column = "id"
            lookup_value = id

        if lookup_column is None:
            return None

        cur.execute(
            f"""
            SELECT m.id, m.tmdb_id, m.tvdb_id, m.title, m.original_title, m.year,
                   m.poster, m.poster_url, m.backdrop_url, m.plot, m.tagline, m.rating,
                   m.vote_count, m.genres, m.studio, m.country, m.runtime, m.premiered,
                    m.mpaa, m.trailer, m.artwork, m.collection,
                    m."cast", m.writers, m.directors, m.ratings, m.uniqueids, m.anime, m.anidb_id, m.anilist_id, m.mal_id,
                    (SELECT s.url FROM sources s WHERE s.movie_id = m.id
                     ORDER BY s.rank DESC, s.id ASC LIMIT 1) AS source_url,
                    (SELECT s.quality FROM sources s WHERE s.movie_id = m.id
                     ORDER BY s.rank DESC, s.id ASC LIMIT 1) AS source_quality
            FROM movies m WHERE m.{lookup_column}=?
            """,
            (lookup_value,),
        )
        row = cur.fetchone()
        if row:
            result = dict(row)
            cur.execute(
                """
                SELECT s.url, s.quality, s.server, s.path, s.rank
                FROM sources s WHERE s.movie_id=?
                ORDER BY s.rank DESC, s.id ASC
                """,
                (result["id"],),
            )
            result["sources"] = [dict(r) for r in cur.fetchall()]
            return result
        return None

    def list_movies(self, title=None, year=None, limit=None):
        """Return movies, optionally filtered by title (LIKE) and/or year.

        Filtering is pushed down to SQL so the SQLite engine (C-compiled)
        does the work instead of loading rows into Python memory.  This
        keeps memory allocation minimal on low-power Kodi hardware.
        """
        conditions = []
        params = []
        if title is not None:
            conditions.append("m.title LIKE ?")
            params.append("%" + str(title) + "%")
        if year is not None:
            conditions.append("m.year = ?")
            params.append(year)

        where_clause = ""
        if conditions:
            where_clause = " WHERE " + " AND ".join(conditions)

        limit_clause = ""
        if limit is not None:
            limit_clause = " LIMIT ?"
            params.append(limit)

        cur = self.connection.cursor()
        cur.execute(
            """
            SELECT m.id, m.tmdb_id, m.tvdb_id, m.title, m.original_title, m.year,
                   m.poster, m.poster_url, m.backdrop_url, m.plot, m.tagline, m.rating,
                   m.vote_count, m.genres, m.studio, m.country, m.runtime, m.premiered,
                    m.mpaa, m.trailer, m.artwork, m.collection,
                    m."cast", m.writers, m.directors, m.ratings, m.uniqueids, m.anime, m.anidb_id, m.anilist_id, m.mal_id,
                    (SELECT s.url FROM sources s WHERE s.movie_id = m.id
                     ORDER BY s.rank DESC, s.id ASC LIMIT 1) AS source_url,
                    (SELECT s.quality FROM sources s WHERE s.movie_id = m.id
                     ORDER BY s.rank DESC, s.id ASC LIMIT 1) AS source_quality
            FROM movies m
            """
            + where_clause
            + " ORDER BY m.title"
            + limit_clause,
            tuple(params),
        )
        return [dict(row) for row in cur.fetchall()]

    def add_source(self, movie_id, server, path, url, quality=None):
        rank = QUALITY_RANK.get((quality or "").lower(), 0)
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT OR IGNORE INTO sources (movie_id, server, path, url, quality, rank)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (movie_id, server, path, url, quality, rank),
        )
        self.connection.commit()
        return cur.lastrowid if cur.rowcount else None

    def get_all_movie_sources(self):
        cur = self.connection.cursor()
        cur.execute(
            """
            SELECT m.id, m.title, s.url, s.quality
            FROM movies m JOIN sources s ON s.movie_id = m.id
            """
        )
        return [dict(row) for row in cur.fetchall()]

    def get_sources_for_movie(self, movie_id):
        """Return all sources for a movie, ordered by rank then id."""
        cur = self.connection.cursor()
        cur.execute(
            """
            SELECT server, path, url, quality
            FROM sources
            WHERE movie_id=?
            ORDER BY rank DESC, id ASC
            """,
            (movie_id,),
        )
        return [dict(row) for row in cur.fetchall()]

    def get_sources_by_url(self, url):
        """Return sources (server, path, url, quality) matching a URL."""
        cur = self.connection.cursor()
        cur.execute(
            """
            SELECT server, path, url, quality
            FROM sources
            WHERE url=?
            ORDER BY rank DESC, id ASC
            """,
            (url,),
        )
        return [dict(row) for row in cur.fetchall()]

    def update_source_url(self, old_url, new_url):
        cur = self.connection.cursor()
        cur.execute("UPDATE sources SET url=? WHERE url=?", (new_url, old_url))
        self.connection.commit()
        return cur.rowcount

    def get_scanned_folder(self, folder_path, server):
        cur = self.connection.cursor()
        cur.execute(
            """
            SELECT folder_path, folder_type, file_count, server
            FROM scanned_folders WHERE folder_path=? AND server=?
            """,
            (folder_path, server),
        )
        row = cur.fetchone()
        return dict(row) if row else None

    def upsert_scanned_folder(self, folder_path, folder_type, file_count, server):
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO scanned_folders (folder_path, folder_type, file_count, server, updated)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(folder_path, server) DO UPDATE SET
                folder_type = excluded.folder_type,
                file_count = excluded.file_count,
                server = excluded.server,
                updated = CURRENT_TIMESTAMP
            """,
            (folder_path, folder_type, file_count, server),
        )
        self.connection.commit()
        return cur.rowcount

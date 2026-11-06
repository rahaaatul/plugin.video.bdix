"""
BDIX db.media — MediaDatabase: SQLite store for scraped media (movies + shows).

Extracted from resources/lib/database.py as part of the file/folder
reorganisation. No logic changes — pure structural split.
"""

from resources.lib.db.base import QUALITY_RANK, _BaseDB


class MediaDatabase(_BaseDB):
    """SQLite store for scraped movies and TV shows."""

    def _create_schema(self):
        cur = self.connection.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS media (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                tmdb_id    INTEGER,
                tvdb_id    INTEGER,
                type       TEXT NOT NULL DEFAULT 'movie',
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
                ratings        TEXT,
                tags           TEXT,
                uniqueids      TEXT,
                anime          INTEGER DEFAULT 0,
                anidb_id       TEXT,
                anilist_id     TEXT,
                mal_id         TEXT,
                top250         INTEGER,
                budget         INTEGER,
                revenue        INTEGER,
                popularity     REAL,
                original_language TEXT,
                spoken_languages TEXT,
                status         TEXT,
                homepage       TEXT,
                updated        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS sources (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                media_id  INTEGER,
                server    TEXT NOT NULL,
                path      TEXT NOT NULL,
                url       TEXT NOT NULL,
                quality   TEXT,
                rank      INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (media_id) REFERENCES media(id) ON DELETE CASCADE
            )
            """
        )
        cur.execute("CREATE INDEX IF NOT EXISTS idx_sources_media_id ON sources(media_id)")
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_sources_media_rank ON sources(media_id, rank DESC)"
        )
        cur.execute("CREATE INDEX IF NOT EXISTS idx_media_tmdb_id ON media(tmdb_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_media_tvdb_id ON media(tvdb_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_media_type ON media(type)")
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

    # --- media ---
    def upsert_media(
        self,
        id=None,
        tmdb_id=None,
        tvdb_id=None,
        type=None,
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
        tags=None,
        uniqueids=None,
        anime=None,
        anidb_id=None,
        anilist_id=None,
        mal_id=None,
        top250=None,
        budget=None,
        revenue=None,
        popularity=None,
        original_language=None,
        spoken_languages=None,
        status=None,
        homepage=None,
    ):
        cur = self.connection.cursor()
        columns = []
        values = []

        def _add(col, val):
            columns.append(col)
            values.append(val)

        _add("tmdb_id", tmdb_id)
        _add("tvdb_id", tvdb_id)
        _add("type", type or "movie")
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
        _add("tags", tags)
        _add("uniqueids", uniqueids)
        _add("anime", anime)
        _add("anidb_id", anidb_id)
        _add("anilist_id", anilist_id)
        _add("mal_id", mal_id)
        _add("top250", top250)
        _add("budget", budget)
        _add("revenue", revenue)
        _add("popularity", popularity)
        _add("original_language", original_language)
        _add("spoken_languages", spoken_languages)
        _add("status", status)
        _add("homepage", homepage)
        _add("updated", "CURRENT_TIMESTAMP")

        existing_id = None
        if id is not None:
            cur.execute("SELECT id FROM media WHERE id=?", (id,))
            row = cur.fetchone()
            if row:
                existing_id = row["id"]
        elif tmdb_id is not None:
            cur.execute("SELECT id FROM media WHERE tmdb_id=?", (tmdb_id,))
            row = cur.fetchone()
            if row:
                existing_id = row["id"]
        elif tvdb_id is not None:
            cur.execute("SELECT id FROM media WHERE tvdb_id=?", (tvdb_id,))
            row = cur.fetchone()
            if row:
                existing_id = row["id"]

        if existing_id is not None:
            update_cols = [c for c in columns if c != "updated"]
            update_vals = [v for c, v in zip(columns, values) if c != "updated"]
            set_clause = ", ".join(f"{c} = ?" for c in update_cols)
            cur.execute(
                f"""
                UPDATE media SET {set_clause}, updated = CURRENT_TIMESTAMP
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
            INSERT INTO media ({col_list})
            VALUES ({placeholders})
            """,
            tuple(values),
        )
        self.connection.commit()
        return cur.lastrowid

    def get_media(self, tmdb_id=None, tvdb_id=None, id=None, type=None):
        """Look up a media item by tmdb_id, then tvdb_id, then id."""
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

        if type is not None:
            cur.execute(
                f"""
                SELECT m.id, m.tmdb_id, m.tvdb_id, m.type, m.title, m.original_title, m.year,
                       m.poster, m.poster_url, m.backdrop_url, m.plot, m.tagline, m.rating,
                       m.vote_count, m.genres, m.studio, m.country, m.runtime, m.premiered,
                        m.mpaa, m.trailer, m.artwork, m.collection,
                        m."cast", m.writers, m.directors, m.ratings, m.tags, m.uniqueids, m.top250, m.anime, m.anidb_id, m.anilist_id, m.mal_id,
                       (SELECT s.url FROM sources s WHERE s.media_id = m.id
                        ORDER BY s.rank DESC, s.id ASC LIMIT 1) AS source_url,
                       (SELECT s.quality FROM sources s WHERE s.media_id = m.id
                        ORDER BY s.rank DESC, s.id ASC LIMIT 1) AS source_quality
                FROM media m WHERE m.{lookup_column}=? AND m.type=?
                """,
                (lookup_value, type),
            )
        else:
            cur.execute(
                f"""
                SELECT m.id, m.tmdb_id, m.tvdb_id, m.type, m.title, m.original_title, m.year,
                       m.poster, m.poster_url, m.backdrop_url, m.plot, m.tagline, m.rating,
                       m.vote_count, m.genres, m.studio, m.country, m.runtime, m.premiered,
                        m.mpaa, m.trailer, m.artwork, m.collection,
                        m."cast", m.writers, m.directors, m.ratings, m.tags, m.uniqueids, m.top250, m.anime, m.anidb_id, m.anilist_id, m.mal_id,
                       (SELECT s.url FROM sources s WHERE s.media_id = m.id
                        ORDER BY s.rank DESC, s.id ASC LIMIT 1) AS source_url,
                       (SELECT s.quality FROM sources s WHERE s.media_id = m.id
                        ORDER BY s.rank DESC, s.id ASC LIMIT 1) AS source_quality
                FROM media m WHERE m.{lookup_column}=?
                """,
                (lookup_value,),
            )
        row = cur.fetchone()
        if row:
            result = dict(row)
            cur.execute(
                """
                SELECT s.url, s.quality, s.server, s.path, s.rank
                FROM sources s WHERE s.media_id=?
                ORDER BY s.rank DESC, s.id ASC
                """,
                (result["id"],),
            )
            result["sources"] = [dict(r) for r in cur.fetchall()]
            return result
        return None

    def list_media(self, type="movie", title=None, year=None, limit=None):
        """Return media items, optionally filtered by type/title/year.

        Filtering is pushed down to SQL so the SQLite engine (C-compiled)
        does the work instead of loading rows into Python memory.  This
        keeps memory allocation minimal on low-power Kodi hardware.
        """
        conditions = ["m.type=?"]
        params = [type]
        if title is not None:
            conditions.append("m.title LIKE ?")
            params.append("%" + str(title) + "%")
        if year is not None:
            conditions.append("m.year = ?")
            params.append(year)

        where_clause = " WHERE " + " AND ".join(conditions)

        limit_clause = ""
        if limit is not None:
            limit_clause = " LIMIT ?"
            params.append(limit)

        cur = self.connection.cursor()
        cur.execute(
            """
            SELECT m.id, m.tmdb_id, m.tvdb_id, m.type, m.title, m.original_title, m.year,
                   m.poster, m.poster_url, m.backdrop_url, m.plot, m.tagline, m.rating,
                   m.vote_count, m.genres, m.studio, m.country, m.runtime, m.premiered,
                    m.mpaa, m.trailer, m.artwork, m.collection,
                    m."cast", m.writers, m.directors, m.ratings, m.tags, m.uniqueids, m.top250, m.anime, m.anidb_id, m.anilist_id, m.mal_id,
                   (SELECT s.url FROM sources s WHERE s.media_id = m.id
                    ORDER BY s.rank DESC, s.id ASC LIMIT 1) AS source_url,
                   (SELECT s.quality FROM sources s WHERE s.media_id = m.id
                    ORDER BY s.rank DESC, s.id ASC LIMIT 1) AS source_quality
            FROM media m
            """
            + where_clause
            + " ORDER BY m.title"
            + limit_clause,
            tuple(params),
        )
        return [dict(row) for row in cur.fetchall()]

    def add_source(self, media_id, server, path, url, quality=None):
        rank = QUALITY_RANK.get((quality or "").lower(), 0)
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT OR IGNORE INTO sources (media_id, server, path, url, quality, rank)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (media_id, server, path, url, quality, rank),
        )
        self.connection.commit()
        return cur.lastrowid if cur.rowcount else None

    def get_all_media_sources(self):
        cur = self.connection.cursor()
        cur.execute(
            """
            SELECT m.id, m.title, s.url, s.quality
            FROM media m JOIN sources s ON s.media_id = m.id
            """
        )
        return [dict(row) for row in cur.fetchall()]

    def get_sources_for_media(self, media_id):
        """Return all sources for a media item, ordered by rank then id."""
        cur = self.connection.cursor()
        cur.execute(
            """
            SELECT server, path, url, quality
            FROM sources
            WHERE media_id=?
            ORDER BY rank DESC, id ASC
            """,
            (media_id,),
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

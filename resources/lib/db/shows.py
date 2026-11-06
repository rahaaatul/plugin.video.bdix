"""
BDIX db.shows — ShowDatabase: SQLite store for scraped TV shows, seasons, episodes.

Extracted from resources/lib/database.py as part of the file/folder
reorganisation. No logic changes — pure structural split.
"""

import sqlite3

from resources.lib.db.base import _BaseDB


class ShowDatabase(_BaseDB):
    """SQLite store for scraped TV shows, seasons, and episodes."""

    def _create_schema(self):
        cur = self.connection.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS tvshows (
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
                premiered      TEXT,
                mpaa           TEXT,
                status         TEXT,
                trailer        TEXT,
                artwork        TEXT,
                collection     TEXT,
                cast           TEXT,
                writers        TEXT,
                ratings          TEXT,
                tags           TEXT,
                type           TEXT,
                original_language   TEXT,
                in_production   INTEGER DEFAULT 0,
                languages   TEXT,
                networks   TEXT,
                popularity     REAL,
                spoken_languages TEXT,
                last_air_date   TEXT,
                next_episode_to_air TEXT,
                number_of_episodes INTEGER,
                homepage   TEXT,
                created_by   TEXT,
                content_ratings   TEXT,
                uniqueids      TEXT,
                seasons_count  INTEGER,
                anime          INTEGER DEFAULT 0,
                anidb_id       TEXT,
                anilist_id     TEXT,
                mal_id         TEXT,
                updated        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        # Migration for existing databases: add id/tmdb_id/tvdb_id columns
        for col_def in (
            "ALTER TABLE tvshows ADD COLUMN id INTEGER",
            "ALTER TABLE tvshows ADD COLUMN tmdb_id INTEGER",
            "ALTER TABLE tvshows ADD COLUMN tvdb_id INTEGER",
            "ALTER TABLE tvshows ADD COLUMN anime INTEGER DEFAULT 0",
            "ALTER TABLE tvshows ADD COLUMN anidb_id TEXT",
            "ALTER TABLE tvshows ADD COLUMN anilist_id TEXT",
            "ALTER TABLE tvshows ADD COLUMN mal_id TEXT",
            "ALTER TABLE tvshows ADD COLUMN writers TEXT",
            "ALTER TABLE tvshows ADD COLUMN ratings TEXT",
            "ALTER TABLE tvshows ADD COLUMN status TEXT",
            "ALTER TABLE tvshows ADD COLUMN type TEXT",
            "ALTER TABLE tvshows ADD COLUMN original_language TEXT",
            "ALTER TABLE tvshows ADD COLUMN in_production INTEGER DEFAULT 0",
            "ALTER TABLE tvshows ADD COLUMN languages TEXT",
            "ALTER TABLE tvshows ADD COLUMN networks TEXT",
        ):
            try:
                cur.execute(col_def)
            except sqlite3.OperationalError:
                pass
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS seasons (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                show_id    INTEGER NOT NULL,
                season     INTEGER NOT NULL,
                title        TEXT,
                poster_url   TEXT,
                plot         TEXT,
                episode_count INTEGER DEFAULT 0,
                updated      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (show_id) REFERENCES tvshows(id) ON DELETE CASCADE,
                UNIQUE (show_id, season)
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS episodes (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                show_id    INTEGER NOT NULL,
                season     INTEGER NOT NULL,
                episode    INTEGER NOT NULL,
                title        TEXT,
                plot         TEXT,
                rating       REAL,
                vote_count   INTEGER,
                air_date     TEXT,
                poster_url   TEXT,
                backdrop_url TEXT,
                url          TEXT NOT NULL,
                quality      TEXT,
                rank         INTEGER NOT NULL DEFAULT 0,
                uniqueids    TEXT,
                cast         TEXT,
                writers      TEXT,
                directors    TEXT,
                runtime      INTEGER,
                episode_type TEXT,
                production_code TEXT,
                guest_stars  TEXT,
                updated      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (show_id) REFERENCES tvshows(id) ON DELETE CASCADE,
                UNIQUE (show_id, season, episode)
            )
            """
        )
        cur.execute("CREATE INDEX IF NOT EXISTS idx_tvshows_tmdb_id ON tvshows(tmdb_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_tvshows_tvdb_id ON tvshows(tvdb_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_seasons_show ON seasons(show_id, season)")
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_episodes_show_season_ep "
            "ON episodes(show_id, season, episode)"
        )
        self.connection.commit()

    # --- tvshows ---
    def upsert_tvshow(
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
        premiered=None,
        mpaa=None,
        trailer=None,
        artwork=None,
        collection=None,
        cast=None,
        writers=None,
        ratings=None,
        tags=None,
        status=None,
        uniqueids=None,
        seasons_count=None,
        anime=None,
        anidb_id=None,
        anilist_id=None,
        mal_id=None,
        type=None,
        original_language=None,
        in_production=None,
        languages=None,
        networks=None,
        popularity=None,
        spoken_languages=None,
        last_air_date=None,
        next_episode_to_air=None,
        number_of_episodes=None,
        homepage=None,
        created_by=None,
        content_ratings=None,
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
        _add("premiered", premiered)
        _add("mpaa", mpaa)
        _add("trailer", trailer)
        _add("artwork", artwork)
        _add("collection", collection)
        _add("cast", cast)
        _add("writers", writers)
        _add("ratings", ratings)
        _add("tags", tags)
        _add("status", status)
        _add("uniqueids", uniqueids)
        _add("seasons_count", seasons_count)
        _add("anime", anime)
        _add("anidb_id", anidb_id)
        _add("anilist_id", anilist_id)
        _add("mal_id", mal_id)
        _add("type", type)
        _add("original_language", original_language)
        _add("in_production", in_production)
        _add("languages", languages)
        _add("networks", networks)
        _add("popularity", popularity)
        _add("spoken_languages", spoken_languages)
        _add("last_air_date", last_air_date)
        _add("next_episode_to_air", next_episode_to_air)
        _add("number_of_episodes", number_of_episodes)
        _add("homepage", homepage)
        _add("created_by", created_by)
        _add("content_ratings", content_ratings)
        _add("updated", "CURRENT_TIMESTAMP")

        existing_id = None
        if id is not None:
            cur.execute("SELECT id FROM tvshows WHERE id=?", (id,))
            row = cur.fetchone()
            if row:
                existing_id = row["id"]
        elif tmdb_id is not None:
            cur.execute("SELECT id FROM tvshows WHERE tmdb_id=?", (tmdb_id,))
            row = cur.fetchone()
            if row:
                existing_id = row["id"]
        elif tvdb_id is not None:
            cur.execute("SELECT id FROM tvshows WHERE tvdb_id=?", (tvdb_id,))
            row = cur.fetchone()
            if row:
                existing_id = row["id"]

        if existing_id is not None:
            update_cols = [c for c in columns if c != "updated"]
            update_vals = [v for c, v in zip(columns, values) if c != "updated"]
            set_clause = ", ".join(f"{c} = ?" for c in update_cols)
            cur.execute(
                f"""
                UPDATE tvshows SET {set_clause}, updated = CURRENT_TIMESTAMP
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
            INSERT INTO tvshows ({col_list})
            VALUES ({placeholders})
            """,
            tuple(values),
        )
        self.connection.commit()
        return cur.lastrowid

    def get_tvshow(self, tmdb_id=None, tvdb_id=None, id=None):
        """Look up a TV show by tmdb_id, then tvdb_id, then id."""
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
            SELECT id, tmdb_id, tvdb_id, title, original_title, year,
                   poster, poster_url, backdrop_url, plot, tagline, rating,
                   vote_count, genres, studio, country, premiered,
                   mpaa, trailer, artwork, collection,
                   "cast", writers, ratings, status, uniqueids, seasons_count, anime, anidb_id, anilist_id, mal_id
            FROM tvshows WHERE {lookup_column}=?
            """,
            (lookup_value,),
        )
        row = cur.fetchone()
        return dict(row) if row else None

    def list_tvshows(self):
        cur = self.connection.cursor()
        cur.execute(
            """
            SELECT id, tmdb_id, tvdb_id, title, original_title, year,
                   poster, poster_url, backdrop_url, plot, tagline, rating,
                   vote_count, genres, studio, country, premiered,
                   mpaa, trailer, artwork, collection,
                   "cast", writers, ratings, status, uniqueids, seasons_count, anime, anidb_id, anilist_id, mal_id
            FROM tvshows ORDER BY title
            """
        )
        return [dict(row) for row in cur.fetchall()]

    # --- seasons ---
    def upsert_season(
        self, show_id, season, title=None, poster_url=None, plot=None, episode_count=None
    ):
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO seasons (show_id, season, title, poster_url, plot, episode_count, updated)
            VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(show_id, season) DO UPDATE SET
                title         = excluded.title,
                poster_url    = excluded.poster_url,
                plot          = excluded.plot,
                episode_count = excluded.episode_count,
                updated       = CURRENT_TIMESTAMP
            """,
            (show_id, season, title, poster_url, plot, episode_count),
        )
        self.connection.commit()
        return cur.lastrowid

    def list_seasons(self, show_id):
        cur = self.connection.cursor()
        cur.execute(
            """
            SELECT season, title, poster_url, plot, episode_count
            FROM seasons WHERE show_id=? ORDER BY season
            """,
            (show_id,),
        )
        return [dict(row) for row in cur.fetchall()]

    # --- episodes ---
    def upsert_episode(
        self,
        show_id,
        season,
        episode,
        title=None,
        plot=None,
        rating=None,
        vote_count=None,
        air_date=None,
        poster_url=None,
        backdrop_url=None,
        url=None,
        quality=None,
        uniqueids=None,
        cast=None,
        writers=None,
        directors=None,
        runtime=None,
        episode_type=None,
        production_code=None,
        guest_stars=None,
    ):
        from resources.lib.db.base import QUALITY_RANK

        rank = QUALITY_RANK.get((quality or "").lower(), 0)
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO episodes (
                show_id, season, episode, title, plot, rating,
                vote_count, air_date, poster_url, backdrop_url, url, quality,
                rank, uniqueids, cast, writers, directors,
                runtime, episode_type, production_code, guest_stars, updated
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(show_id, season, episode) DO UPDATE SET
                title        = excluded.title,
                plot         = excluded.plot,
                rating       = excluded.rating,
                vote_count   = excluded.vote_count,
                air_date     = excluded.air_date,
                poster_url   = excluded.poster_url,
                backdrop_url = excluded.backdrop_url,
                url          = excluded.url,
                quality      = excluded.quality,
                rank         = excluded.rank,
                uniqueids    = excluded.uniqueids,
                cast         = excluded.cast,
                writers      = excluded.writers,
                directors    = excluded.directors,
                runtime      = excluded.runtime,
                episode_type = excluded.episode_type,
                production_code = excluded.production_code,
                guest_stars  = excluded.guest_stars,
                updated      = CURRENT_TIMESTAMP
            """,
            (
                show_id,
                season,
                episode,
                title,
                plot,
                rating,
                vote_count,
                air_date,
                poster_url,
                backdrop_url,
                url,
                quality,
                rank,
                uniqueids,
                cast,
                writers,
                directors,
                runtime,
                episode_type,
                production_code,
                guest_stars,
            ),
        )
        self.connection.commit()
        return cur.lastrowid

    def get_episode(self, show_id, season, episode):
        cur = self.connection.cursor()
        cur.execute(
            """
            SELECT season, episode, title, plot, rating, vote_count,
                   air_date, poster_url, backdrop_url, url, quality, uniqueids, "cast", writers, directors, directors
            FROM episodes
            WHERE show_id=? AND season=? AND episode=?
            """,
            (show_id, season, episode),
        )
        row = cur.fetchone()
        return dict(row) if row else None

    def list_episodes(self, show_id, season):
        cur = self.connection.cursor()
        cur.execute(
            """
            SELECT season, episode, title, plot, rating, vote_count,
                   air_date, poster_url, backdrop_url, url, quality, uniqueids, "cast", writers, directors
            FROM episodes
            WHERE show_id=? AND season=? ORDER BY episode
            """,
            (show_id, season),
        )
        return [dict(row) for row in cur.fetchall()]

    def get_all_tv_sources(self):
        cur = self.connection.cursor()
        cur.execute(
            """
            SELECT show_id, season, episode, url
            FROM episodes
            """
        )
        return [dict(row) for row in cur.fetchall()]

    def update_source_url(self, old_url, new_url):
        cur = self.connection.cursor()
        cur.execute("UPDATE episodes SET url=? WHERE url=?", (new_url, old_url))
        self.connection.commit()
        return cur.rowcount

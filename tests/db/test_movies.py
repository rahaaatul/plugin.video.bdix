"""
TDD tests for resources/lib.db.movies — MediaDatabase.

Tests run against a real in-memory SQLite database so schema and dedup
behaviour are verified end-to-end, not mocked.
"""

from resources.lib.db.media import MediaDatabase


def test_schema_creates_movies_and_sources_tables():
    """Both tables must exist after initialisation."""
    db = MediaDatabase(":memory:")
    try:
        cur = db.connection.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = {row[0] for row in cur.fetchall()}
        assert "media" in tables
        assert "sources" in tables
        assert "scanned_folders" in tables
    finally:
        db.close()


def test_schema_has_id_tmdb_id_tvdb_id_columns():
    """movies table must have id, tmdb_id, tvdb_id columns (no real_tmdb_id)."""
    db = MediaDatabase(":memory:")
    try:
        cur = db.connection.cursor()
        cur.execute("PRAGMA table_info(media)")
        cols = {row[1] for row in cur.fetchall()}
        assert "id" in cols
        assert "tmdb_id" in cols
        assert "tvdb_id" in cols
        assert "real_tmdb_id" not in cols
    finally:
        db.close()


def test_insert_movie_returns_id():
    """Inserting a movie returns the auto-increment row id."""
    db = MediaDatabase(":memory:")
    try:
        movie_id = db.upsert_media(
            tmdb_id=550,
            title="Fight Club",
            year=1999,
            poster="/poster.jpg",
            plot="A ticking-time-bomb insomniac...",
        )
        assert isinstance(movie_id, int)
        assert movie_id > 0
    finally:
        db.close()


def test_upsert_movie_dedupes_by_tmdb_id():
    """Re-inserting the same TMDB id updates, never duplicates."""
    db = MediaDatabase(":memory:")
    try:
        first = db.upsert_media(tmdb_id=550, title="Fight Club", year=1999)
        second = db.upsert_media(tmdb_id=550, title="Fight Club (Director's Cut)", year=1999)
        assert first == second

        cur = db.connection.cursor()
        cur.execute("SELECT COUNT(*) FROM media WHERE tmdb_id=550")
        assert cur.fetchone()[0] == 1
    finally:
        db.close()


def test_upsert_movie_dedupes_by_tvdb_id():
    """Re-inserting the same TVDB id updates, never duplicates."""
    db = MediaDatabase(":memory:")
    try:
        first = db.upsert_media(tvdb_id=99999, title="Movie via TVDB", year=2000)
        second = db.upsert_media(tvdb_id=99999, title="Updated via TVDB", year=2000)
        assert first == second

        cur = db.connection.cursor()
        cur.execute("SELECT COUNT(*) FROM media WHERE tvdb_id=99999")
        assert cur.fetchone()[0] == 1
    finally:
        db.close()


def test_add_source_links_to_movie_by_movie_id():
    """A source row references a movie by movie_id (row id)."""
    db = MediaDatabase(":memory:")
    try:
        movie_id = db.upsert_media(tmdb_id=550, title="Fight Club", year=1999)
        source_id = db.add_source(
            media_id=movie_id,
            server="172.16.50.7",
            path="/DHAKA-FLIX-7/English Movies/(1960-1994)/Fight Club/Fight Club.mkv",
            url="http://172.16.50.7/DHAKA-FLIX-7/English Movies/(1960-1994)/Fight Club/Fight Club.mkv",
            quality="720p",
        )
        assert source_id is not None

        cur = db.connection.cursor()
        cur.execute("SELECT COUNT(*) FROM sources WHERE media_id=?", (movie_id,))
        assert cur.fetchone()[0] == 1
    finally:
        db.close()


def test_get_movie_returns_sources():
    """Fetching a movie includes all its sources."""
    db = MediaDatabase(":memory:")
    try:
        movie_id = db.upsert_media(tmdb_id=550, title="Fight Club", year=1999)
        db.add_source(
            media_id=movie_id,
            server="server-a",
            path="/movies/Fight Club.mkv",
            url="http://server-a/movies/Fight Club.mkv",
            quality="720p",
        )
        db.add_source(
            media_id=movie_id,
            server="server-b",
            path="/movies/Fight Club 1080p.mkv",
            url="http://server-b/movies/Fight Club 1080p.mkv",
            quality="1080p",
        )

        movie = db.get_media(tmdb_id=550, type="movie")
        assert movie is not None
        assert movie["tmdb_id"] == 550
        assert movie["title"] == "Fight Club"
        assert len(movie["sources"]) == 2
    finally:
        db.close()


def test_get_movie_by_tvdb_id():
    """get_movie can look up by tvdb_id when tmdb_id is None."""
    db = MediaDatabase(":memory:")
    try:
        movie_id = db.upsert_media(tvdb_id=77777, title="TVDB Movie", year=2000)
        movie = db.get_media(tvdb_id=77777, type="movie")
        assert movie is not None
        assert movie["id"] == movie_id
        assert movie["title"] == "TVDB Movie"
    finally:
        db.close()


def test_get_movie_by_id():
    """get_movie can look up by row id."""
    db = MediaDatabase(":memory:")
    try:
        movie_id = db.upsert_media(tmdb_id=550, title="Fight Club", year=1999)
        movie = db.get_media(id=movie_id, type="movie")
        assert movie is not None
        assert movie["id"] == movie_id
        assert movie["tmdb_id"] == 550
    finally:
        db.close()


def test_get_movie_unknown_returns_none():
    """A TMDB id that doesn't exist returns None."""
    db = MediaDatabase(":memory:")
    try:
        assert db.get_media(tmdb_id=99999, type="movie") is None
        assert db.get_media(tvdb_id=99999, type="movie") is None
        assert db.get_media(id=99999, type="movie") is None
    finally:
        db.close()


def test_list_movies_returns_all():
    """All inserted movies are listed."""
    db = MediaDatabase(":memory:")
    try:
        db.upsert_media(tmdb_id=1, title="Movie A", year=2000)
        db.upsert_media(tmdb_id=2, title="Movie B", year=2001)

        movies = db.list_media(type="movie")
        assert len(movies) == 2
        titles = {m["title"] for m in movies}
        assert titles == {"Movie A", "Movie B"}
    finally:
        db.close()


def test_list_movies_includes_id_and_tvdb_id():
    """list_movies rows include id and tvdb_id (not real_tmdb_id)."""
    db = MediaDatabase(":memory:")
    try:
        db.upsert_media(tmdb_id=1, tvdb_id=100, title="Movie A", year=2000)

        movies = db.list_media(type="movie")
        assert len(movies) == 1
        assert "id" in movies[0]
        assert movies[0]["tvdb_id"] == 100
        assert "real_tmdb_id" not in movies[0]
    finally:
        db.close()


def test_source_quality_ranking_prefers_1080p_over_720p():
    """Sources are ranked so 1080p sorts above 720p."""
    db = MediaDatabase(":memory:")
    try:
        movie_id = db.upsert_media(tmdb_id=550, title="Fight Club", year=1999)
        db.add_source(
            media_id=movie_id, server="a", path="/a.mkv", url="http://a/a.mkv", quality="720p"
        )
        db.add_source(
            media_id=movie_id,
            server="b",
            path="/b.mkv",
            url="http://b/b.mkv",
            quality="1080p",
        )

        movie = db.get_media(tmdb_id=550, type="movie")
        sources = movie["sources"]  # pyrefly: ignore[unsupported-operation]
        assert sources[0]["quality"] == "1080p"
        assert sources[1]["quality"] == "720p"
    finally:
        db.close()


def test_scanned_folder_composite_key_with_server():
    """scanned_folders uses (folder_path, server) as composite primary key."""
    db = MediaDatabase(":memory:")
    try:
        # Same folder path on two different servers — both should be stored
        db.upsert_scanned_folder("/movies/(2026)/", "movie_year", 10, "server-a")
        db.upsert_scanned_folder("/movies/(2026)/", "movie_year", 10, "server-b")

        a = db.get_scanned_folder("/movies/(2026)/", "server-a")
        b = db.get_scanned_folder("/movies/(2026)/", "server-b")
        assert a is not None
        assert b is not None
        assert a["server"] == "server-a"
        assert b["server"] == "server-b"

        # Upsert on server-a should not affect server-b
        db.upsert_scanned_folder("/movies/(2026)/", "movie_year", 99, "server-a")
        a2 = db.get_scanned_folder("/movies/(2026)/", "server-a")
        b2 = db.get_scanned_folder("/movies/(2026)/", "server-b")
        assert a2["file_count"] == 99  # pyrefly: ignore[unsupported-operation]
        assert b2["file_count"] == 10  # pyrefly: ignore[unsupported-operation]
    finally:
        db.close()

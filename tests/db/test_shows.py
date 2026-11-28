"""
TDD tests for resources/lib.db.media — MediaDatabase (shows).

Tests run against a real in-memory SQLite database.
"""

from resources.lib.db.media import MediaDatabase


def test_schema_creates_media_seasons_episodes_tables():
    """All tables must exist after initialisation."""
    db = MediaDatabase(":memory:")
    try:
        cur = db.connection.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = {row[0] for row in cur.fetchall()}
        assert "media" in tables
        assert "seasons" in tables
        assert "episodes" in tables
        assert "sources" in tables
        assert "scanned_folders" in tables
    finally:
        db.close()


def test_schema_has_id_tmdb_id_tvdb_id_columns():
    """media table must have id, tmdb_id, tvdb_id columns."""
    db = MediaDatabase(":memory:")
    try:
        cur = db.connection.cursor()
        cur.execute("PRAGMA table_info(media)")
        cols = {row[1] for row in cur.fetchall()}
        assert "id" in cols
        assert "tmdb_id" in cols
        assert "tvdb_id" in cols
    finally:
        db.close()


def test_schema_seasons_episodes_use_media_id():
    """seasons and episodes reference media.id via media_id FK."""
    db = MediaDatabase(":memory:")
    try:
        cur = db.connection.cursor()
        cur.execute("PRAGMA table_info(seasons)")
        season_cols = {row[1] for row in cur.fetchall()}
        assert "media_id" in season_cols

        cur.execute("PRAGMA table_info(episodes)")
        ep_cols = {row[1] for row in cur.fetchall()}
        assert "media_id" in ep_cols
    finally:
        db.close()


def test_upsert_show_returns_id():
    """Inserting a TV show returns the auto-increment row id."""
    db = MediaDatabase(":memory:")
    try:
        show_id = db.upsert_media(
            type="show",
            tmdb_id=72107,
            title="Breaking Bad",
            year=2008,
        )
        assert isinstance(show_id, int)
        assert show_id > 0
    finally:
        db.close()


def test_get_show_unknown_returns_none():
    """A TMDB id that doesn't exist returns None."""
    db = MediaDatabase(":memory:")
    try:
        assert db.get_media(tmdb_id=99999, type="show") is None
        assert db.get_media(tvdb_id=99999, type="show") is None
        assert db.get_media(id=99999, type="show") is None
    finally:
        db.close()


def test_get_show_by_tvdb_id():
    """get_media can look up a show by tvdb_id."""
    db = MediaDatabase(":memory:")
    try:
        show_id = db.upsert_media(type="show", tvdb_id=72107, title="Breaking Bad", year=2008)
        show = db.get_media(tvdb_id=72107, type="show")
        assert show is not None
        assert show["id"] == show_id
        assert show["title"] == "Breaking Bad"
    finally:
        db.close()


def test_upsert_and_list_seasons():
    """Seasons can be inserted and listed."""
    db = MediaDatabase(":memory:")
    try:
        show_id = db.upsert_media(type="show", tmdb_id=72107, title="Breaking Bad", year=2008)
        db.upsert_season(media_id=show_id, season=1, title="Season 1")
        db.upsert_season(media_id=show_id, season=2, title="Season 2")

        seasons = db.list_seasons(show_id)
        assert len(seasons) == 2
        assert seasons[0]["season"] == 1
        assert seasons[1]["season"] == 2
    finally:
        db.close()


def test_upsert_and_list_episodes():
    """Episodes can be inserted and listed."""
    db = MediaDatabase(":memory:")
    try:
        show_id = db.upsert_media(type="show", tmdb_id=72107, title="Breaking Bad", year=2008)
        db.upsert_season(media_id=show_id, season=1)
        db.upsert_episode(
            media_id=show_id,
            season=1,
            episode=1,
            title="Pilot",
            url="http://server/ep1.mkv",
            quality="720p",
        )
        db.upsert_episode(
            media_id=show_id,
            season=1,
            episode=2,
            title="Cat's in the Bag...",
            url="http://server/ep2.mkv",
            quality="1080p",
        )

        episodes = db.list_episodes(show_id, 1)
        assert len(episodes) == 2
        assert episodes[0]["episode"] == 1
        assert episodes[1]["episode"] == 2
    finally:
        db.close()


def test_get_episode_unknown_returns_none():
    """A non-existent episode returns None."""
    db = MediaDatabase(":memory:")
    try:
        assert db.get_episode(media_id=72107, season=1, episode=1) is None
    finally:
        db.close()

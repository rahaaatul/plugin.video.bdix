"""
TDD tests for resources/lib.db.shows — ShowDatabase.

Tests run against a real in-memory SQLite database.
"""

from resources.lib.db.shows import ShowDatabase


def test_schema_creates_tvshows_seasons_episodes_tables():
    """All three tables must exist after initialisation."""
    db = ShowDatabase(":memory:")
    try:
        cur = db.connection.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = {row[0] for row in cur.fetchall()}
        assert "tvshows" in tables
        assert "seasons" in tables
        assert "episodes" in tables
    finally:
        db.close()


def test_schema_has_id_tmdb_id_tvdb_id_columns():
    """tvshows table must have id, tmdb_id, tvdb_id columns (no real_tmdb_id)."""
    db = ShowDatabase(":memory:")
    try:
        cur = db.connection.cursor()
        cur.execute("PRAGMA table_info(tvshows)")
        cols = {row[1] for row in cur.fetchall()}
        assert "id" in cols
        assert "tmdb_id" in cols
        assert "tvdb_id" in cols
        assert "real_tmdb_id" not in cols
    finally:
        db.close()


def test_schema_seasons_episodes_use_show_id():
    """seasons and episodes reference tvshows.id via show_id FK."""
    db = ShowDatabase(":memory:")
    try:
        cur = db.connection.cursor()
        cur.execute("PRAGMA table_info(seasons)")
        season_cols = {row[1] for row in cur.fetchall()}
        assert "show_id" in season_cols
        assert "show_tmdb_id" not in season_cols

        cur.execute("PRAGMA table_info(episodes)")
        ep_cols = {row[1] for row in cur.fetchall()}
        assert "show_id" in ep_cols
        assert "show_tmdb_id" not in ep_cols
    finally:
        db.close()


def test_upsert_tvshow_returns_id():
    """Inserting a TV show returns the auto-increment row id."""
    db = ShowDatabase(":memory:")
    try:
        show_id = db.upsert_tvshow(
            tmdb_id=72107,
            title="Breaking Bad",
            year=2008,
        )
        assert isinstance(show_id, int)
        assert show_id > 0
    finally:
        db.close()


def test_get_tvshow_unknown_returns_none():
    """A TMDB id that doesn't exist returns None."""
    db = ShowDatabase(":memory:")
    try:
        assert db.get_tvshow(tmdb_id=99999) is None
        assert db.get_tvshow(tvdb_id=99999) is None
        assert db.get_tvshow(id=99999) is None
    finally:
        db.close()


def test_get_tvshow_by_tvdb_id():
    """get_tvshow can look up by tvdb_id."""
    db = ShowDatabase(":memory:")
    try:
        show_id = db.upsert_tvshow(tvdb_id=72107, title="Breaking Bad", year=2008)
        show = db.get_tvshow(tvdb_id=72107)
        assert show is not None
        assert show["id"] == show_id
        assert show["title"] == "Breaking Bad"
    finally:
        db.close()


def test_upsert_and_list_seasons():
    """Seasons can be inserted and listed."""
    db = ShowDatabase(":memory:")
    try:
        show_id = db.upsert_tvshow(tmdb_id=72107, title="Breaking Bad", year=2008)
        db.upsert_season(show_id=show_id, season=1, title="Season 1")
        db.upsert_season(show_id=show_id, season=2, title="Season 2")

        seasons = db.list_seasons(show_id)
        assert len(seasons) == 2
        assert seasons[0]["season"] == 1
        assert seasons[1]["season"] == 2
    finally:
        db.close()


def test_upsert_and_list_episodes():
    """Episodes can be inserted and listed."""
    db = ShowDatabase(":memory:")
    try:
        show_id = db.upsert_tvshow(tmdb_id=72107, title="Breaking Bad", year=2008)
        db.upsert_season(show_id=show_id, season=1)
        db.upsert_episode(
            show_id=show_id,
            season=1,
            episode=1,
            title="Pilot",
            url="http://server/ep1.mkv",
            quality="720p",
        )
        db.upsert_episode(
            show_id=show_id,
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
    db = ShowDatabase(":memory:")
    try:
        assert db.get_episode(show_id=72107, season=1, episode=1) is None
    finally:
        db.close()

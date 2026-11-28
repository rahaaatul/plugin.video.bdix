"""
TDD tests for resources/lib.db.manager — DatabaseManager.

Tests run against a real temp directory with per-year databases.
"""

import shutil
import tempfile

from resources.lib.db.manager import DatabaseManager


def test_manager_list_movies_across_years():
    """Movies from multiple year databases are aggregated."""
    tmpdir = tempfile.mkdtemp()
    try:
        db = DatabaseManager(tmpdir)
        try:
            db.upsert_media(tmdb_id=1, year=2026, title="Movie 2026")
            db.upsert_media(tmdb_id=2, year=2025, title="Movie 2025")

            movies = db.list_media(type="movie")
            assert len(movies) == 2
            titles = {m["title"] for m in movies}
            assert titles == {"Movie 2026", "Movie 2025"}
        finally:
            db.close_all()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_manager_get_movie_across_years():
    """get_movie searches across all year databases."""
    tmpdir = tempfile.mkdtemp()
    try:
        db = DatabaseManager(tmpdir)
        try:
            db.upsert_media(tmdb_id=550, year=2026, title="Fight Club")

            movie = db.get_media(tmdb_id=550, type="movie")
            assert movie is not None
            assert movie["title"] == "Fight Club"
            assert db.get_media(tmdb_id=99999, type="movie") is None
        finally:
            db.close_all()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_manager_upsert_movie_returns_id():
    """upsert_media returns the row id, not the tmdb_id."""
    tmpdir = tempfile.mkdtemp()
    try:
        db = DatabaseManager(tmpdir)
        try:
            movie_id = db.upsert_media(tmdb_id=550, year=2026, title="Fight Club")
            assert isinstance(movie_id, int)
            assert movie_id > 0
        finally:
            db.close_all()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_manager_add_source_uses_media_id():
    """add_source takes media_id (row id), not tmdb_id."""
    tmpdir = tempfile.mkdtemp()
    try:
        db = DatabaseManager(tmpdir)
        try:
            media_id = db.upsert_media(tmdb_id=1, year=2026, title="Movie")
            source_id = db.add_source(
                media_id=media_id,
                year=2026,
                server="srv",
                path="/p.mkv",
                url="http://old/url.mkv",
                quality="720p",
            )
            assert source_id is not None
        finally:
            db.close_all()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_manager_list_tvshows_across_years():
    """TV shows from multiple year databases are aggregated."""
    tmpdir = tempfile.mkdtemp()
    try:
        db = DatabaseManager(tmpdir)
        try:
            db.upsert_media(type="show", tmdb_id=1, year=2026, title="Show 2026")
            db.upsert_media(type="show", tmdb_id=2, year=2025, title="Show 2025")

            shows = db.list_tvshows()
            assert len(shows) == 2
            titles = {s["title"] for s in shows}
            assert titles == {"Show 2026", "Show 2025"}
        finally:
            db.close_all()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_manager_upsert_tvshow_returns_id():
    """upsert_media(type="show") returns the row id, not the tmdb_id."""
    tmpdir = tempfile.mkdtemp()
    try:
        db = DatabaseManager(tmpdir)
        try:
            show_id = db.upsert_media(type="show", tmdb_id=1, year=2026, title="Show")
            assert isinstance(show_id, int)
            assert show_id > 0
        finally:
            db.close_all()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_manager_upsert_season_uses_media_id():
    """upsert_season takes media_id (row id), not show_id."""
    tmpdir = tempfile.mkdtemp()
    try:
        db = DatabaseManager(tmpdir)
        try:
            media_id = db.upsert_media(type="show", tmdb_id=2, year=2026, title="Show")
            season_id = db.upsert_season(media_id=media_id, year=2026, season=1, title="Season 1")
            assert season_id is not None
        finally:
            db.close_all()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_manager_upsert_episode_uses_media_id():
    """upsert_episode takes media_id (row id), not show_id."""
    tmpdir = tempfile.mkdtemp()
    try:
        db = DatabaseManager(tmpdir)
        try:
            media_id = db.upsert_media(type="show", tmdb_id=2, year=2026, title="Show")
            db.upsert_season(media_id=media_id, year=2026, season=1)
            ep_id = db.upsert_episode(
                media_id=media_id,
                year=2026,
                season=1,
                episode=1,
                url="http://old/url.mkv",
                quality="720p",
            )
            assert ep_id is not None
        finally:
            db.close_all()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_manager_update_source_url_both_databases():
    """update_source_url updates both movie and TV databases."""
    tmpdir = tempfile.mkdtemp()
    try:
        db = DatabaseManager(tmpdir)
        try:
            media_id = db.upsert_media(tmdb_id=1, year=2026, title="Movie")
            db.add_source(
                media_id=media_id,
                year=2026,
                server="srv",
                path="/p.mkv",
                url="http://old/url.mkv",
                quality="720p",
            )
            show_id = db.upsert_media(type="show", tmdb_id=2, year=2026, title="Show")
            db.upsert_episode(
                media_id=show_id,
                year=2026,
                season=1,
                episode=1,
                url="http://old/url.mkv",
                quality="720p",
            )

            total = db.update_source_url("http://old/url.mkv", "http://new/url.mkv")
            assert total == 2
        finally:
            db.close_all()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

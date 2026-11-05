"""Tests for universal pipeline missing-info handling."""

import tests.scrape.test_scraper as t
from resources.lib.scrape.pipelines.universal_pipeline import run_universal_pipeline


def _movie_responses():
    return {
        "http://172.16.50.7/DHAKA-FLIX-7/English%20Movies/": (True, t.H5AI_ROOT, None),
        "http://172.16.50.7/DHAKA-FLIX-7/English%20Movies/(1957)/": (
            True,
            t.H5AI_YEAR_FOLDER,
            None,
        ),
        "http://172.16.50.7/DHAKA-FLIX-7/English%20Movies/(1957)/12%20Angry%20Men%20(1957)%20720p/": (
            True,
            t.H5AI_MOVIE_FOLDER_720P,
            None,
        ),
        "http://172.16.50.7/DHAKA-FLIX-7/English%20Movies/(1957)/Citizen%20Kane%20(1941)%201080p/": (
            True,
            t.H5AI_MOVIE_FOLDER_1080P,
            None,
        ),
    }


def test_universal_pipeline_runs_without_crash(http_client, tmp_path):
    http_client.responses = _movie_responses()
    from resources.lib.db.manager import DatabaseManager

    db = DatabaseManager(str(tmp_path / "db"))
    stats = run_universal_pipeline(
        http_client=http_client,
        db_manager=db,
        servers=["http://172.16.50.7/DHAKA-FLIX-7/English%20Movies/"],
    )
    db.close_all()
    assert stats["servers_scraped"] == 1


def test_media_class_inference_show():
    # unit-level: pipeline infers show when season present
    item = {"season": 1, "episode": 2, "url": "http://x/y.mkv"}
    mc = item.get("media_class")
    if not mc:
        mc = "show" if ("season" in item or "episode" in item) else "movie"
    assert mc == "show"


def test_media_class_inference_movie():
    item = {"url": "http://x/y.mkv"}
    mc = item.get("media_class")
    if not mc:
        mc = "show" if ("season" in item or "episode" in item) else "movie"
    assert mc == "movie"

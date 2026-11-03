"""
Indexing cycle runner.

Encapsulates a single scrape cycle against all configured BDIX servers so
the Kodi Monitor loop in service.py stays thin and focused.
"""

import time
import xbmc

from resources.lib.core.http import HttpClient
from resources.lib.core.matcher import match_filename
from resources.lib.core.servers import MOVIE_SERVERS
from resources.lib.core.settings import get_setting_int
from resources.lib.db.manager import DatabaseManager
from resources.lib.scrape.movie_pipeline import run_scrape


def run_indexing_cycle(addon, db_path):
    """Perform one indexing cycle against all configured servers."""
    limit = get_setting_int(addon, "scrape_limit", 0)

    http_client = HttpClient()
    db = DatabaseManager(db_path)
    try:
        stats = run_scrape(
            http_client=http_client,
            db_manager=db,
            servers=MOVIE_SERVERS,
            matcher=match_filename,
            limit=limit,
        )
        xbmc.log(
            "BDIX service: indexed {} servers, {} videos, {} movies, {} sources".format(
                stats["servers_scraped"],
                stats["videos_found"],
                stats["movies_stored"],
                stats["sources_added"],
            ),
            xbmc.LOGDEBUG,
        )
        for err in stats["errors"]:  # pyrefly: ignore[not-iterable]
            xbmc.log(f"BDIX service: {err}", xbmc.LOGERROR)
    finally:
        db.close_all()

    # Record last index timestamp only if the scrape completed without errors
    scrape_complete = not stats.get("errors")
    addon.setSetting("scrape_complete", "true" if scrape_complete else "false")
    if scrape_complete:
        addon.setSetting("last_scrape", str(time.time()))

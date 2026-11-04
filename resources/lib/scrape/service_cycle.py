"""
Indexing cycle runner.
"""

import time
import xbmc

from resources.lib.core.http import HttpClient
from resources.lib.core.settings import get_setting_int
from resources.lib.db.manager import DatabaseManager
from resources.lib.scrape.pipelines.universal_pipeline import run_universal_pipeline


def run_indexing_cycle(addon, db_path):
    limit = get_setting_int(addon, "scrape_limit", 0)

    http_client = HttpClient()
    db = DatabaseManager(db_path)
    stats = {"servers_scraped": 0, "movies_stored": 0, "shows_found": 0,
             "episodes_stored": 0, "sources_added": 0, "errors": []}
    try:
        result = run_universal_pipeline(
            http_client=http_client,
            db_manager=db,
            addon=addon,
            limit=limit,
        )
        if isinstance(result, dict):
            stats.update(result)
        xbmc.log(
            "BDIX service: indexed {} servers".format(
                stats.get("servers_scraped", 0)
            ),
            xbmc.LOGDEBUG,
        )
        for err in (stats.get("errors") or []):
            xbmc.log(f"BDIX service: {err}", xbmc.LOGERROR)
    except Exception as exc:
        stats.setdefault("errors", []).append(str(exc))
        xbmc.log("BDIX service: indexing failed: {}".format(exc), xbmc.LOGERROR)
    finally:
        db.close_all()
    scrape_complete = not stats.get("errors")
    addon.setSetting("scrape_complete", "true" if scrape_complete else "false")
    if scrape_complete:
        addon.setSetting("last_scrape", str(time.time()))
    return stats

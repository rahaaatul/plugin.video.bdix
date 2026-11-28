"""
Indexing cycle runner.
"""

import time
import traceback

try:
    import requests
except ImportError:  # pragma: no cover - Kodi provides script.module.requests
    requests = None

import sqlite3
import xbmc

from resources.lib.core.http import HttpClient
from resources.lib.core.indexlock import release, stop_requested, try_acquire
from resources.lib.core.settings import get_setting_int, is_indexing_error_notifications_enabled
from resources.lib.core.telemetry import log, log_and_notify, log_exception
from resources.lib.db.manager import DatabaseManager
from resources.lib.scrape.pipelines.universal_pipeline import run_universal_pipeline


def run_indexing_cycle(addon, db_path):
    limit = get_setting_int(addon, "max_entries_per_server", 0)

    # Only one indexing run may execute at a time across the service and any
    # plugin-triggered run. If another run holds the lock, skip this cycle.
    if not try_acquire():
        log("BDIX service: indexing already in progress, skipping cycle", addon=addon)
        return {
            "servers_scraped": 0,
            "movies_stored": 0,
            "shows_found": 0,
            "episodes_stored": 0,
            "sources_added": 0,
            "errors": [],
        }

    http_client = HttpClient()
    db = DatabaseManager(db_path)
    stats = {
        "servers_scraped": 0,
        "movies_stored": 0,
        "shows_found": 0,
        "episodes_stored": 0,
        "sources_added": 0,
        "errors": [],
    }
    try:
        result = run_universal_pipeline(
            http_client=http_client,
            db_manager=db,
            addon=addon,
            limit=limit,
            abort=stop_requested,
        )
        if isinstance(result, dict):
            stats.update(result)
        log(
            "BDIX service: indexed {} servers".format(stats.get("servers_scraped", 0)),
            xbmc.LOGDEBUG,
        )
        for err in stats.get("errors") or []:
            log(f"BDIX service: {err}", xbmc.LOGERROR)
    except (requests.RequestException, sqlite3.Error, OSError) as exc:
        stats.setdefault("errors", []).append(str(exc))
        log_exception("service_cycle.run_indexing_cycle", exc, level=xbmc.LOGERROR, addon=addon)
        log_and_notify(
            "Background indexing failed.",
            technical_details=traceback.format_exc(),
            level=xbmc.LOGERROR,
            addon=addon,
            notify=is_indexing_error_notifications_enabled(addon),
        )
    except Exception as exc:  # pragma: no cover - safety net
        stats.setdefault("errors", []).append(str(exc))
        log_exception("service_cycle.run_indexing_cycle", exc, level=xbmc.LOGERROR, addon=addon)
        log_and_notify(
            "Background indexing failed.",
            technical_details=traceback.format_exc(),
            level=xbmc.LOGERROR,
            addon=addon,
            notify=is_indexing_error_notifications_enabled(addon),
        )
    finally:
        db.close_all()
        release()
    scrape_complete = not stats.get("errors")
    addon.setSetting("scrape_complete", "true" if scrape_complete else "false")
    if scrape_complete:
        addon.setSetting("last_scrape", str(time.time()))
    return stats

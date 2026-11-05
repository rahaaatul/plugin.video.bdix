"""
BDIX Kodi service entry point.

Runs as a background service (xbmc.service extension). Indexes configured
BDIX h5ai servers on a recurring schedule and populates the local library
database so Kodi library clicks route through this addon for playback.

Pure scheduling logic lives in resources.lib.core.schedule (unit-tested).
Indexing cycle execution lives in resources.lib.scrape.service_cycle.
This file handles the Kodi-specific Monitor loop and settings integration.
"""

import xbmc
import xbmcvfs
from typing import Any

from resources.lib.core.schedule import (
    interval_to_seconds,
    is_scrape_due,
    parse_interval_setting,
)
from resources.lib.core.settings import (
    _get_addon,
    get_setting,
    is_first_run_index_prompt_shown,
    is_indexing_error_notifications_enabled,
    is_startup_notifications_enabled,
)
from resources.lib.core.telemetry import log, log_exception, notify_error, notify_info
from resources.lib.scrape.service_cycle import run_indexing_cycle

ADDON = _get_addon()
ADDON_ID = ADDON.getAddonInfo("id")
DB_PATH = xbmcvfs.translatePath("special://temp/plugin.video.bdix")


def main(monitor: Any | None = None, indexing_cycle_fn: Any | None = None) -> None:
    if monitor is None:
        monitor = xbmc.Monitor()
    if indexing_cycle_fn is None:
        indexing_cycle_fn = run_indexing_cycle

    auto_indexing = get_setting(ADDON, "auto_scrape", "") != "false"
    index_on_start = get_setting(ADDON, "scrape_on_start", "") != "false"

    interval_type, interval_value = parse_interval_setting(
        get_setting(ADDON, "scrape_interval_type", "hours") or "hours",
        get_setting(ADDON, "scrape_interval_value", 6) or 6,
    )
    interval_seconds = interval_to_seconds(interval_type, interval_value)

    # First-pass indexing on start if enabled and never indexed before.
    # Wait for the user to answer the first-run prompt before indexing
    # automatically — otherwise a fresh install indexes before the user
    # has opened the addon and answered the prompt.
    last_index = get_setting(ADDON, "last_scrape", "") or ""
    if index_on_start and not last_index and is_first_run_index_prompt_shown(ADDON):
        log("BDIX service: first start, running initial indexing", addon=ADDON)
        try:
            stats = indexing_cycle_fn(ADDON, DB_PATH)
            if is_startup_notifications_enabled(ADDON):
                notify_info(
                    "BDIX initial indexing complete: {} movies, {} shows".format(
                        stats.get("movies_stored", 0), stats.get("shows_found", 0)
                    )
                )
        except Exception as exc:  # pragma: no cover - defensive
            log_exception("service.main.initial_indexing", exc, level=xbmc.LOGERROR, addon=ADDON)
            if is_indexing_error_notifications_enabled(ADDON):
                notify_error("BDIX initial indexing failed: {}".format(exc))

    # Main service loop
    while not monitor.abortRequested():
        # Wait for the interval, or until Kodi requests abort
        if monitor.waitForAbort(interval_seconds if interval_seconds > 0 else 3600):
            break

        if not auto_indexing:
            continue

        due, reason = is_scrape_due(
            get_setting(ADDON, "last_scrape", "") or "",
            interval_type,
            interval_value,
        )
        log(f"BDIX service: indexing check - {reason}", addon=ADDON)

        if due:
            try:
                indexing_cycle_fn(ADDON, DB_PATH)
            except Exception as exc:  # pragma: no cover - defensive
                log_exception("service.main.indexing_cycle", exc, level=xbmc.LOGERROR, addon=ADDON)
                if is_indexing_error_notifications_enabled(ADDON):
                    notify_error("BDIX indexing cycle failed: {}".format(exc))

    log("BDIX service: stopping", addon=ADDON)


if __name__ == "__main__":
    main()

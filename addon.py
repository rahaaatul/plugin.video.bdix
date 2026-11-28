"""
BDIX - Kodi Omega Add-on Entry Point

- Browse: lists indexed movies from the local SQLite database
- Play:  looks up TMDB id, selects a source per setting, resolves to direct URL
- Index: crawls configured BDIX h5ai servers and populates the database
"""

import json
import sys
import threading
import time
import xbmc
import xbmcgui
import xbmcplugin
import xbmcvfs
from pathlib import Path
from urllib.parse import quote, unquote

from resources.lib.core.http import HttpClient
from resources.lib.core.library import _parse_artwork, movie_to_item, select_source
from resources.lib.core.schedule import is_scrape_due
from resources.lib.core.servers import SERVERS as _all_servers
from resources.lib.core.settings import (
    _get_addon,
    get_scrape_notify_batch_size,
    get_scrape_notify_frequency,
    is_first_run_index_prompt_shown,
    is_scrape_notify_movies,
    is_scraping_notifications_enabled,
    is_startup_notifications_enabled,
    mark_index_prompt_shown,
)
from resources.lib.core.settings import (
    get_setting as _get_setting,
)
from resources.lib.core.settings import (
    get_setting_int as _get_setting_int,
)
from resources.lib.core.telemetry import (
    ProgressOverlay,
    log,
    log_exception,
    notify_error,
    notify_info,
)
from resources.lib.db.manager import DatabaseManager
from resources.lib.scrape.pipelines.universal_pipeline import run_universal_pipeline

ADDON = _get_addon()
ADDON_ID = ADDON.getAddonInfo("id")
ADDON_NAME = ADDON.getAddonInfo("name")
DB_PATH = xbmcvfs.translatePath("special://temp/plugin.video.bdix")

log(
    "addon.py module loaded, id={} name={} version={}".format(
        ADDON_ID, ADDON_NAME, ADDON.getAddonInfo("version")
    ),
    level=xbmc.LOGINFO,
    addon=ADDON,
)


def parse_args(argstring):
    """Parse the plugin query string into a dict."""
    if not argstring:
        return {}
    argstring = argstring.removeprefix("?")
    result = {}
    for part in argstring.split("&"):
        if "=" in part:
            key, value = part.split("=", 1)
            result[unquote(key)] = unquote(value)
        else:
            result[unquote(part)] = ""
    return result


def build_url(base, **params):
    """Build a plugin:// URL with query parameters."""
    parts = []
    for key, value in params.items():
        parts.append(key + "=" + quote(str(value), safe="%/"))
    return base + "?" + "&".join(parts)


def get_setting(key, default=None):
    """Read a setting, falling back to default if missing/empty."""
    return _get_setting(ADDON, key, default)


def get_setting_int(key, default):
    """Read a numeric setting as int."""
    return _get_setting_int(ADDON, key, default)


def get_database():
    """Open (creating if needed) the BDIX database manager."""
    log(f"get_database(): opening {DB_PATH}")
    return DatabaseManager(DB_PATH)


def get_servers():
    """Return all server URLs sourced from providers."""
    return list(_all_servers)


def _expose_available_art(listitem, item):
    """Expose every artwork URL from the database artwork JSON to Kodi."""
    try:
        aw = json.loads(item.get("artwork") or "{}") or {}
    except (ValueError, TypeError):
        aw = {}
    fanart_urls = []
    for arttype, images in aw.items():
        if not isinstance(images, list):
            continue
        for img in images:
            if not isinstance(img, dict) or not img.get("url"):
                continue
            url = img["url"]
            preview = img.get("preview") or url
            try:
                listitem.addAvailableArtwork(url, arttype, preview=preview)
            except TypeError:
                try:
                    listitem.addAvailableArtwork(url, arttype)
                except Exception:
                    pass
            if arttype == "fanart":
                fanart_urls.append({"image": url, "preview": preview})
    try:
        listitem.setAvailableFanart(fanart_urls)
    except Exception:
        pass


def force_stop_indexing(addon_handle, base_url):
    """Force-stop an in-progress indexing run.

    Resets the scrape_in_progress setting so that a stale in-progress flag
    does not block future indexing runs. The actual scraper thread will
    continue until it observes the abort flag (e.g. via the progress dialog
    Cancel button) or completes on its own — Python threads cannot be
    killed asynchronously.
    """
    log("force_stop_indexing(): reset scrape_in_progress flag")
    ADDON.setSetting("scrape_in_progress", "false")
    ADDON.setSetting("force_stop_indexing", "false")
    xbmcgui.Dialog().notification(
        ADDON_NAME,
        "Force stop requested. Indexing flag reset.",
        xbmcgui.NOTIFICATION_INFO,
        4000,
    )


def _mark_scrape_complete(stats):
    """Record scrape completion state in settings.

    Sets scrape_complete=true/false based on whether stats has errors,
    and writes last_scrape timestamp only on successful completion.
    """
    scrape_complete = not stats.get("errors")
    ADDON.setSetting("scrape_complete", "true" if scrape_complete else "false")
    if scrape_complete:
        ADDON.setSetting("last_scrape", str(time.time()))
    ADDON.setSetting("scrape_in_progress", "false")


def _run_indexing_with_progress(
    dialog_title, thread_target, stats_defaults, notification_msg=None, on_complete=None
):
    """Run indexing on a background thread with a cancelable progress dialog.

    thread_target(abort_cb, progress, result): performs scraping, stores
        stats in result["stats"], updates progress["percent"] via its own
        progress_cb closure.
    stats_defaults: default stats dict used when the thread yields none.
    notification_msg: format string for the completion notification, or None.
    on_complete: callable(stats) invoked after completion (e.g. browse).
    """
    dialog = xbmcgui.DialogProgress()
    dialog.create("BDIX", dialog_title)

    progress = {"percent": 0}
    abort_flag = {"abort": False}
    result = {}
    canceled = {"canceled": False}

    def abort_cb():
        return dialog.iscanceled() or abort_flag["abort"]

    def wrapped_target():
        thread_target(abort_cb, progress, result)

    thread = threading.Thread(target=wrapped_target, daemon=True)
    thread.start()

    while thread.is_alive():
        if dialog.iscanceled():
            abort_flag["abort"] = True
            canceled["canceled"] = True
            dialog.close()
            break
        dialog.update(progress["percent"])
        xbmc.sleep(200)

    # Don't block indefinitely on a canceled run; the daemon thread will
    # finish on its own once it observes the abort flag.
    if thread.is_alive():
        thread.join(timeout=5000)

    dialog.close()

    if canceled["canceled"]:
        return result

    stats = result.get("stats", stats_defaults)

    # Record last index timestamp
    ADDON.setSetting("last_scrape", str(time.time()))

    if notification_msg and is_scraping_notifications_enabled(ADDON):
        if isinstance(stats, dict):
            notify_info(
                notification_msg
                % (
                    stats.get("movies_stored", 0),
                    stats.get("sources_added", 0),
                )
            )
        else:
            notify_info(notification_msg % stats)

    for err in stats.get("errors", []):
        log(f"BDIX indexing error: {err}", xbmc.LOGERROR)

    if on_complete:
        on_complete(stats)

    return result


def index(addon_handle, base_url):
    """Manual index action: crawl all servers, populate DB, then browse.

    Runs the scrape on a background thread so the progress dialog stays
    responsive and the user can cancel.  ``run_universal_pipeline`` reports progress via
    ``progress_callback`` and checks ``abort`` between servers.
    When called as a script (addon_handle == -1), runs synchronously so the
    scrape completes before the script exits.
    """
    log(f"index() called: base_url={base_url}")
    limit = get_setting_int("max_entries_per_server", 0)

    servers = get_servers()
    http_client = HttpClient(delay=get_setting_int("request_delay", 0))
    db_manager = get_database()
    log(f"index(): servers={servers} db_path={DB_PATH}")

    if addon_handle == -1:
        # Script mode: run synchronously so the scrape completes before exit.
        log("index(): script mode, creating xbmc.Monitor()")
        monitor = xbmc.Monitor()
        log("index(): xbmc.Monitor() created")

        def abort_cb():
            return monitor.abortRequested()

        log("index(): calling run_universal_pipeline()")
        ADDON.setSetting("scrape_in_progress", "true")
        try:
            stats = run_universal_pipeline(
                http_client=http_client,
                db_manager=db_manager,
                servers=servers,
                addon=ADDON,
                limit=limit,
                progress_callback=None,
                abort=abort_cb,
            )
        finally:
            db_manager.close_all()
            ADDON.setSetting("scrape_in_progress", "false")

        xbmcgui.Dialog().notification(
            ADDON_NAME,
            "Indexing complete: {} movies, {} shows, {} sources".format(
                stats.get("movies_stored", 0),
                stats.get("shows_found", 0),
                stats.get("sources_added", 0),
            ),
            xbmcgui.NOTIFICATION_INFO,
            5000,
        )
        for err in stats.get("errors", []):
            log(f"BDIX indexing error: {err}", xbmc.LOGERROR)
        _mark_scrape_complete(stats)
        browse_movies(addon_handle, base_url)
        return

    def thread_target(abort_cb, progress, result):
        def progress_cb(servers_scraped, videos_found, movies_stored, sources_added):
            if videos_found > 0:
                progress["percent"] = min(100, int(movies_stored * 100 / videos_found))
            elif servers:
                progress["percent"] = min(100, servers_scraped * 100 // len(servers))

        try:
            stats = run_universal_pipeline(
                http_client=http_client,
                db_manager=db_manager,
                servers=servers,
                addon=ADDON,
                limit=limit,
                progress_callback=progress_cb,
                abort=abort_cb,
            )
        finally:
            db_manager.close_all()
            ADDON.setSetting("scrape_in_progress", "false")
        result["stats"] = stats

    _run_indexing_with_progress(
        "Indexing servers...",
        thread_target,
        {
            "servers_scraped": 0,
            "videos_found": 0,
            "movies_stored": 0,
            "sources_added": 0,
            "errors": [],
        },
        notification_msg="Indexing complete: %d movies, %d sources",
        on_complete=lambda stats: browse_movies(addon_handle, base_url),
    )


def should_index_on_start():
    """Pure decision: should we index on this addon start?

    Returns (should_index: bool, reason: str).
    """
    index_on_start = get_setting("index_on_start") != "false"
    if not index_on_start:
        return False, "indexing disabled"

    # If a scrape is currently running, don't start another one
    scrape_in_progress = get_setting("scrape_in_progress") == "true"
    if scrape_in_progress:
        return False, "indexing already in progress"

    # If the previous scrape did not complete successfully, always re-index
    # so we resume from the last known state rather than skipping on a stale
    # last_scrape timestamp.
    scrape_complete = get_setting("scrape_complete") == "true"
    if not scrape_complete:
        return True, "previous scrape did not complete"

    last_index = get_setting("last_scrape") or ""
    due, reason = is_scrape_due(
        last_index,
        get_setting("index_interval_type", "hours") or "hours",
        get_setting_int("index_interval_value", 6),
    )
    return due, reason


def _run_background_index(addon_handle, base_url):
    """Run startup indexing on a daemon thread and show notifications instead of a dialog.

    Frequency-aware notifications per user settings.
    """
    log("_run_background_index(): starting background indexing")
    limit = get_setting_int("max_entries_per_server", 0)

    monitor = xbmc.Monitor()

    servers = get_servers()
    http_client = HttpClient(delay=get_setting_int("request_delay", 0))
    db_manager = get_database()
    log(f"_run_background_index(): servers={servers} db_path={DB_PATH}")

    progress = {
        "movies_stored": 0,
        "shows_found": 0,
        "episodes_stored": 0,
    }

    scraping_enabled = is_scraping_notifications_enabled(ADDON)
    freq = get_scrape_notify_frequency(ADDON) if scraping_enabled else "minimal"
    batch_size = get_scrape_notify_batch_size(ADDON)
    if batch_size < 1:
        batch_size = 1

    overlay = None
    if scraping_enabled and freq == "aggressive":
        overlay = ProgressOverlay()
        overlay.create("BDIX", "Indexing started")

    moderate_count = {"n": 0}

    def progress_cb(
        servers_scraped,
        videos_found,
        movies_stored,
        sources_added,
        title=None,
        year=None,
        show_title=None,
        season=None,
        episode=None,
    ):
        progress["movies_stored"] = movies_stored
        if not scraping_enabled:
            return

        if freq == "aggressive" and overlay is not None:
            msg = "{} items scraped".format(progress["movies_stored"])
            if title and is_scrape_notify_movies(ADDON):
                msg = "{} ({})".format(title, year) if year else "{}".format(title)
            overlay.update(0, "BDIX", msg)

        if freq == "moderate":
            if title:
                if is_scrape_notify_movies(ADDON):
                    moderate_count["n"] += 1
                    if moderate_count["n"] % batch_size == 0:
                        notify_info("Indexed {} items".format(moderate_count["n"]))
            # shows: no per-item callback currently

    def abort_cb():
        return monitor.abortRequested()

    def thread_target():
        log("_run_background_index(): thread started")
        ADDON.setSetting("scrape_complete", "false")
        ADDON.setSetting("scrape_in_progress", "true")
        try:
            stats = run_universal_pipeline(
                http_client=http_client,
                db_manager=db_manager,
                servers=servers,
                addon=ADDON,
                limit=limit,
                progress_callback=progress_cb,
                movie_progress_callback=progress_cb,
                tv_progress_callback=None,
                abort=abort_cb,
            )
        finally:
            db_manager.close_all()

        if monitor.abortRequested():
            log("_run_background_index(): aborted by Kodi shutdown")
            ADDON.setSetting("scrape_in_progress", "false")
            if overlay is not None:
                overlay.close()
            return

        scrape_complete = not stats.get("errors")
        ADDON.setSetting("scrape_complete", "true" if scrape_complete else "false")

        if scrape_complete:
            ADDON.setSetting("last_scrape", str(time.time()))

        movies_stored = stats.get("movies_stored", 0)
        shows_found = stats.get("shows_found", 0)
        episodes_stored = stats.get("episodes_stored", 0)

        log(
            "BDIX: background indexing done: {} movies, {} shows, {} episodes".format(
                movies_stored,
                shows_found,
                episodes_stored,
            ),
            xbmc.LOGDEBUG,
        )

        for err in stats.get("errors", []):
            log(f"BDIX background indexing error: {err}", xbmc.LOGERROR)

        if overlay is not None:
            overlay.close()

        if scraping_enabled:
            notify_info(
                "Background indexing complete: {} movies, {} shows, {} episodes".format(
                    movies_stored,
                    shows_found,
                    episodes_stored,
                )
            )

        try:
            xbmc.executebuiltin("Container.Refresh")
        except OSError as exc:
            log(f"BDIX: Container.Refresh failed: {exc}", xbmc.LOGWARNING)

    thread = threading.Thread(target=thread_target, daemon=True)
    thread.start()

    if is_startup_notifications_enabled(ADDON):
        notify_info(
            "Indexing started in background. Movies and Shows folders will populate as indexing runs."
        )

    # Aggressive start toast handled above (startup_notifications). Good.


def maybe_prompt_indexing(addon_handle, base_url):
    """Show a once-only yes/no prompt on first addon open asking whether to index."""
    if is_first_run_index_prompt_shown(ADDON):
        return True

    try:
        choice = xbmcgui.Dialog().yesno(
            "BDIX",
            "Index BDIX servers now to build your local library?",
            nolabel="No",
            yeslabel="Yes",
        )
    except (OSError, RuntimeError) as exc:
        log_exception("addon.maybe_prompt_indexing", exc, level=xbmc.LOGWARNING)
        choice = True

    mark_index_prompt_shown(ADDON, True)

    if choice:
        ADDON.setSetting("auto_index", "true")
        ADDON.setSetting("index_on_start", "true")
        return True

    ADDON.setSetting("auto_index", "false")
    ADDON.setSetting("index_on_start", "false")
    return False


def maybe_index_on_start(addon_handle, base_url):
    """If indexing should run on this start, kick it off in the background.

    Returns True if a background indexing run was started.
    """
    should, reason = should_index_on_start()
    log(f"maybe_index_on_start(): should={should} reason={reason}")

    if not should:
        return False

    _run_background_index(addon_handle, base_url)
    return True


def browse_movies(addon_handle, base_url):
    """List all movies from the local database as Kodi directory items."""
    maybe_index_on_start(addon_handle, base_url)

    db_manager = get_database()
    try:
        movies = db_manager.list_media(type="movie")
    finally:
        db_manager.close_all()

    log(f"browse_movies(): found {len(movies)} movies in DB")

    xbmcplugin.setContent(addon_handle, "movies")
    xbmcplugin.addSortMethod(addon_handle, xbmcplugin.SORT_METHOD_TITLE)
    xbmcplugin.addSortMethod(addon_handle, xbmcplugin.SORT_METHOD_VIDEO_YEAR)
    # Set poster-friendly view mode so icons/posters show in row/list views
    xbmc.executebuiltin("Container.SetViewMode(500)")

    playable_count = 0
    for movie in movies:
        item = movie_to_item(movie)
        if not item["is_playable"]:
            continue
        playable_count += 1

        if _get_setting(ADDON, "keep_original_title") == "true" and item.get("original_title"):
            display_title = item["original_title"]
        else:
            display_title = item["title"]
        listitem = xbmcgui.ListItem(display_title)
        infotag = listitem.getVideoInfoTag()
        infotag.setTitle(display_title)
        if item.get("original_title") and display_title != item["original_title"]:
            infotag.setOriginalTitle(item["original_title"])
        if item.get("year"):
            infotag.setYear(int(item["year"]))
        infotag.setPlot(item.get("plot") or "")
        if item.get("tagline"):
            infotag.setTagLine(item["tagline"])
        if item.get("genres"):
            infotag.setGenres(item["genres"].split(", "))
        if item.get("studio"):
            infotag.setStudios(item["studio"].split(", "))
        if item.get("country"):
            infotag.setCountries(item["country"].split(", "))
        if item.get("writers"):
            infotag.setWriters(item["writers"].split(", "))
        if item.get("directors"):
            infotag.setDirectors(item["directors"].split(", "))
        if item.get("tags"):
            infotag.setTags(item["tags"].split(", "))
        if item.get("premiered"):
            infotag.setPremiered(item["premiered"])
        if item.get("rating") is not None:
            infotag.setUserRating(round(item["rating"]))
        if item.get("runtime") is not None:
            infotag.setDuration(int(item["runtime"]))
        if item.get("vote_count") is not None:
            infotag.setTop250(0)  # placeholder; top250 is a different field
        if item.get("budget") is not None:
            infotag.setInfoLabel("budget", str(item["budget"]))
        if item.get("revenue") is not None:
            infotag.setInfoLabel("revenue", str(item["revenue"]))
        if item.get("popularity") is not None:
            infotag.setInfoLabel("popularity", str(item["popularity"]))
        if item.get("original_language"):
            infotag.setInfoLabel("original_language", item["original_language"])
        if item.get("spoken_languages"):
            infotag.setInfoLabel("spoken_languages", item["spoken_languages"])
        if item.get("status"):
            infotag.setInfoLabel("status", item["status"])
        if item.get("homepage"):
            infotag.setInfoLabel("homepage", item["homepage"])
        ratings = {}
        try:
            ratings = json.loads(item.get("ratings") or "{}") or {}
        except (ValueError, TypeError):
            ratings = {}
        if not ratings and item.get("rating") is not None:
            ratings = {
                "themoviedb": (
                    float(item["rating"] or 0),
                    int(item.get("vote_count") or 0),
                )
            }
        if ratings:
            norm = {
                k: (float(v[0]), int(v[1]))
                for k, v in ratings.items()
                if isinstance(v, (list, tuple)) and len(v) >= 2
            }
            if norm:
                default = "themoviedb" if "themoviedb" in norm else next(iter(norm))
                infotag.setRatings(norm, default)
        if (
            item.get("anidb_id")
            or item.get("anilist_id")
            or item.get("mal_id")
            or item.get("tmdb_id")
            or item.get("tvdb_id")
        ):
            ids = {}
            # AniDB is primary UniqueID for anime, then AniList, MAL, TMDB, TVDB
            if item.get("anidb_id"):
                ids["anidb"] = str(item["anidb_id"])
            if item.get("anilist_id"):
                ids["anilist"] = str(item["anilist_id"])
            if item.get("mal_id"):
                ids["mal"] = str(item["mal_id"])
            if item.get("tmdb_id"):
                ids["tmdb"] = str(item["tmdb_id"])
            if item.get("tvdb_id"):
                ids["tvdb"] = str(item["tvdb_id"])
            primary = (
                "anidb"
                if item.get("anidb_id")
                else (
                    "anilist"
                    if item.get("anilist_id")
                    else (
                        "mal" if item.get("mal_id") else ("tmdb" if item.get("tmdb_id") else "tvdb")
                    )
                )
            )
            infotag.setUniqueIDs(ids, primary)
        if item.get("uniqueids"):
            try:
                uid = json.loads(item["uniqueids"])
                if uid.get("imdb"):
                    infotag.setUniqueIDs({"imdb": uid["imdb"]}, "imdb")
            except (ValueError, TypeError):
                pass
        if item.get("mpaa"):
            infotag.setMpaa(item["mpaa"])
        if item.get("setid"):
            infotag.setSetId(str(item["setid"]))
            infotag.setSetTitle(item.get("settitle") or "")
        if item.get("top250"):
            infotag.setTop250(int(item["top250"]))

        art = _parse_artwork(item)
        if art:
            listitem.setArt(art)
        _expose_available_art(listitem, item)

        cast_raw = item.get("cast")
        if cast_raw:
            try:
                cast_list = json.loads(cast_raw) if isinstance(cast_raw, str) else cast_raw
                actors = [
                    xbmc.Actor(
                        c.get("name", "") if isinstance(c, dict) else "",
                        c.get("role", "") if isinstance(c, dict) else "",
                        c.get("order", 0) if isinstance(c, dict) else 0,
                        c.get("thumbnail", "") if isinstance(c, dict) else "",
                    )
                    for c in (cast_list or [])
                    if isinstance(c, dict)
                ]
                if actors:
                    infotag.setCast(actors)
            except (ValueError, TypeError):
                pass

        # Expose TMDB/TVDB ids so Kodi/TMDb Helper can match this item
        listitem.setProperty("tmdb_id", str(item.get("tmdb_id") or ""))
        listitem.setProperty("tvdb_id", str(item.get("tvdb_id") or ""))
        if item.get("anime"):
            listitem.setProperty("anime", str(item["anime"]))
        # AniDB is primary UniqueID for anime, then AniList, MAL, TMDB, TVDB
        if item.get("anidb_id"):
            listitem.setProperty("UniqueID.anidb", str(item["anidb_id"]))
        if item.get("anilist_id"):
            listitem.setProperty("UniqueID.anilist", str(item["anilist_id"]))
        if item.get("mal_id"):
            listitem.setProperty("UniqueID.mal", str(item["mal_id"]))
        if item.get("tmdb_id"):
            listitem.setProperty("UniqueID.tmdb", str(item["tmdb_id"]))
        if item.get("tvdb_id"):
            listitem.setProperty("UniqueID.tvdb", str(item["tvdb_id"]))
        if item.get("year"):
            listitem.setProperty("year", str(item["year"]))
        if item.get("mpaa"):
            listitem.setProperty("mpaa", item["mpaa"])
        if item.get("trailer"):
            listitem.setProperty("trailer", item["trailer"])
        if item.get("collection"):
            try:
                coll = json.loads(item["collection"])
                if coll.get("name"):
                    listitem.setProperty("collection", coll["name"])
            except (ValueError, TypeError):
                pass

        # Playable: route through this addon's play action
        tmdb_id = item.get("tmdb_id")
        media_id = item.get("id")
        year = item.get("year")
        play_url = build_url(
            base_url,
            action="play",
            tmdb_id=str(tmdb_id) if tmdb_id else "",
            media_id=str(media_id) if media_id else "",
            year=str(year) if year else "",
        )
        listitem.setProperty("IsPlayable", "true")

        xbmcplugin.addDirectoryItem(
            handle=addon_handle,
            url=play_url,
            listitem=listitem,
            isFolder=False,
        )

    xbmcplugin.endOfDirectory(addon_handle, succeeded=True)
    log(f"browse_movies(): added {playable_count} playable items")


def browse(addon_handle, base_url):
    """Root view: show Movies and Shows folders even when empty.

    Background indexing populates the databases, so items appear as they are
    indexed.  The folders always appear so the user can browse them live.
    """
    log(f"browse(): root view called, addon_handle={addon_handle}")
    xbmcplugin.setContent(addon_handle, "videos")
    xbmcplugin.addSortMethod(addon_handle, xbmcplugin.SORT_METHOD_TITLE)
    # Set view mode so root folder icons show in row/list views
    xbmc.executebuiltin("Container.SetViewMode(500)")

    # Movies folder
    movies_url = build_url(base_url, action="browse_movies")
    movies_icon = xbmcvfs.translatePath(
        str(Path(ADDON.getAddonInfo("path")) / "resources" / "icons" / "movies.png")
    )
    movies_item = xbmcgui.ListItem("Movies")
    movies_item.setProperty("IsFolder", "true")
    movies_item.setArt({"icon": movies_icon, "thumb": movies_icon, "poster": movies_icon})
    xbmcplugin.addDirectoryItem(
        handle=addon_handle,
        url=movies_url,
        listitem=movies_item,
        isFolder=True,
    )

    # Shows folder
    shows_url = build_url(base_url, action="browse_tv")
    shows_icon = xbmcvfs.translatePath(
        str(Path(ADDON.getAddonInfo("path")) / "resources" / "icons" / "shows.png")
    )
    shows_item = xbmcgui.ListItem("Shows")
    shows_item.setProperty("IsFolder", "true")
    shows_item.setArt({"icon": shows_icon, "thumb": shows_icon, "poster": shows_icon})
    xbmcplugin.addDirectoryItem(
        handle=addon_handle,
        url=shows_url,
        listitem=shows_item,
        isFolder=True,
    )

    # Update Library item
    update_library_url = build_url(base_url, action="index")
    update_library_icon = xbmcvfs.translatePath(
        str(Path(ADDON.getAddonInfo("path")) / "resources" / "icons" / "settings.png")
    )
    update_library_item = xbmcgui.ListItem("Update Library")
    update_library_item.setArt(
        {"icon": update_library_icon, "thumb": update_library_icon, "poster": update_library_icon}
    )
    xbmcplugin.addDirectoryItem(
        handle=addon_handle,
        url=update_library_url,
        listitem=update_library_item,
        isFolder=False,
    )

    # Force Stop Indexing item
    force_stop_url = build_url(base_url, action="force_stop_indexing")
    force_stop_icon = xbmcvfs.translatePath(
        str(Path(ADDON.getAddonInfo("path")) / "resources" / "icons" / "settings.png")
    )
    force_stop_item = xbmcgui.ListItem("Force Stop Indexing")
    force_stop_item.setArt(
        {"icon": force_stop_icon, "thumb": force_stop_icon, "poster": force_stop_icon}
    )
    xbmcplugin.addDirectoryItem(
        handle=addon_handle,
        url=force_stop_url,
        listitem=force_stop_item,
        isFolder=False,
    )

    # Settings item
    settings_url = build_url(base_url, action="open_settings")
    settings_icon = xbmcvfs.translatePath(
        str(Path(ADDON.getAddonInfo("path")) / "resources" / "icons" / "settings.png")
    )
    settings_item = xbmcgui.ListItem("Settings")
    settings_item.setArt({"icon": settings_icon, "thumb": settings_icon, "poster": settings_icon})
    xbmcplugin.addDirectoryItem(
        handle=addon_handle,
        url=settings_url,
        listitem=settings_item,
        isFolder=False,
    )

    xbmcplugin.endOfDirectory(addon_handle, succeeded=True)


def play(addon_handle, tmdb_id_str, media_id_str="", year_str=""):
    """Resolve a movie to a direct playable URL.

    Primary lookup is by TMDB id.  When a scrape failed to match any TMDB/TVDB
    id (e.g. obscure titles with weird file names), fall back to the row id
    within that movie's year shard so playable-but-unmatched items still
    resolve to their stored source.
    """
    log(f"play(): resolving tmdb_id={tmdb_id_str} media_id={media_id_str} year={year_str}")

    tmdb_id = None
    if tmdb_id_str:
        try:
            tmdb_id = int(tmdb_id_str)
        except (TypeError, ValueError):
            log(f"play(): invalid tmdb_id={tmdb_id_str!r}")
            tmdb_id = None

    media_id = None
    year = None
    if media_id_str:
        try:
            media_id = int(media_id_str)
        except (TypeError, ValueError):
            media_id = None
    if year_str:
        try:
            year = int(year_str)
        except (TypeError, ValueError):
            year = None

    movie = None
    if tmdb_id is not None:
        db_manager = get_database()
        try:
            movie = db_manager.get_media(tmdb_id=tmdb_id, type="movie")
        finally:
            db_manager.close_all()

    # Row-id fallback: lookup within the specific year shard.
    if movie is None and media_id is not None and year is not None:
        db_manager = get_database()
        try:
            db = db_manager.get_db(year)
            movie = db.get_media(id=media_id)
        finally:
            db_manager.close_all()

    if not movie:
        log("play(): movie not found in DB")
        notify_error("Movie not found")
        xbmcplugin.setResolvedUrl(addon_handle, False, xbmcgui.ListItem())
        return

    if not movie["sources"]:
        log(f"play(): movie tmdb_id={movie.get('tmdb_id')} found but has no sources")
        notify_error("No playable source for {}".format(movie.get("title", "unknown")))
        xbmcplugin.setResolvedUrl(addon_handle, False, xbmcgui.ListItem())
        return

    mode = get_setting("source_selection", "auto_highest")
    source_url, source = select_source(movie["sources"], mode)

    if not source_url:
        # 'ask' mode — show source selection dialog
        _show_source_dialog(addon_handle, movie, movie["sources"])
        return

    listitem = xbmcgui.ListItem(movie["title"], path=source_url)
    listitem.setMimeType("video/*")
    listitem.setProperty("IsPlayable", "true")
    listitem.setInfo(
        "video",
        {
            "Title": movie["title"],
            "Year": movie["year"] or 0,
            "Plot": movie["plot"],
        },
    )

    log("Playing {} ({}) from {}".format(movie["title"], source["quality"], source_url))  # pyrefly: ignore[bad-index, unsupported-operation]
    xbmcplugin.setResolvedUrl(addon_handle, True, listitem)


def _show_source_dialog(addon_handle, movie, sources):
    """Let the user pick which source to play (ask mode)."""
    dialog = xbmcgui.Dialog()
    labels = ["{} [{}]".format(s["quality"], s["server"]) for s in sources]
    idx = dialog.select("Choose source for {}".format(movie["title"]), labels)

    if idx < 0:
        # User cancelled
        xbmcplugin.setResolvedUrl(addon_handle, False, xbmcgui.ListItem())
        return

    source = sources[idx]
    listitem = xbmcgui.ListItem(movie["title"], path=source["url"])
    listitem.setMimeType("video/*")
    listitem.setProperty("IsPlayable", "true")
    listitem.setInfo(
        "video",
        {
            "Title": movie["title"],
            "Year": movie["year"] or 0,
            "Plot": movie["plot"],
        },
    )
    xbmcplugin.setResolvedUrl(addon_handle, True, listitem)


def browse_tvshows(addon_handle, base_url):
    """List all TV shows from the local database."""
    maybe_index_on_start(addon_handle, base_url)

    db_manager = get_database()
    try:
        shows = db_manager.list_tvshows()
    finally:
        db_manager.close_all()

    log(f"browse_tvshows(): found {len(shows)} shows in DB")

    if not shows:
        notify_info("No TV shows in library. Run TV indexing from settings.")

    xbmcplugin.setContent(addon_handle, "tvshows")
    xbmcplugin.addSortMethod(addon_handle, xbmcplugin.SORT_METHOD_TITLE)
    # Set poster-friendly view mode so icons/posters show in row/list views
    xbmc.executebuiltin("Container.SetViewMode(500)")

    show_count = 0
    for show in shows:
        if _get_setting(ADDON, "keep_original_title") == "true" and show.get("original_title"):
            display_title = show["original_title"]
        else:
            display_title = show["title"]
        listitem = xbmcgui.ListItem(display_title)
        infotag = listitem.getVideoInfoTag()
        infotag.setMediaType("tvshow")
        infotag.setTitle(display_title)
        if show.get("original_title") and display_title != show["original_title"]:
            infotag.setOriginalTitle(show["original_title"])
        if show.get("year"):
            infotag.setYear(int(show["year"]))
        infotag.setPlot(show.get("plot") or "")
        if show.get("tagline"):
            infotag.setTagLine(show["tagline"])
        if show.get("genres"):
            infotag.setGenres(show["genres"].split(", "))
        if show.get("studio"):
            infotag.setStudios(show["studio"].split(", "))
        if show.get("country"):
            infotag.setCountries(show["country"].split(", "))
        if show.get("writers"):
            infotag.setWriters(show["writers"].split(", "))
        if show.get("tags"):
            infotag.setTags(show["tags"].split(", "))
        if show.get("premiered"):
            infotag.setPremiered(show["premiered"])
        if show.get("rating") is not None:
            infotag.setUserRating(round(show["rating"]))
        if show.get("vote_count") is not None:
            infotag.setTop250(0)
        ratings = {}
        try:
            ratings = json.loads(show.get("ratings") or "{}") or {}
        except (ValueError, TypeError):
            ratings = {}
        if not ratings and show.get("rating") is not None:
            ratings = {
                "themoviedb": (
                    float(show["rating"] or 0),
                    int(show.get("vote_count") or 0),
                )
            }
        if ratings:
            norm = {
                k: (float(v[0]), int(v[1]))
                for k, v in ratings.items()
                if isinstance(v, (list, tuple)) and len(v) >= 2
            }
            if norm:
                default = "themoviedb" if "themoviedb" in norm else next(iter(norm))
                infotag.setRatings(norm, default)
        if (
            show.get("anidb_id")
            or show.get("anilist_id")
            or show.get("mal_id")
            or show.get("tmdb_id")
            or show.get("tvdb_id")
        ):
            ids = {}
            # AniDB is primary UniqueID for anime, then AniList, MAL, TMDB, TVDB
            if show.get("anidb_id"):
                ids["anidb"] = str(show["anidb_id"])
            if show.get("anilist_id"):
                ids["anilist"] = str(show["anilist_id"])
            if show.get("mal_id"):
                ids["mal"] = str(show["mal_id"])
            if show.get("tmdb_id"):
                ids["tmdb"] = str(show["tmdb_id"])
            if show.get("tvdb_id"):
                ids["tvdb"] = str(show["tvdb_id"])
            primary = (
                "anidb"
                if show.get("anidb_id")
                else (
                    "anilist"
                    if show.get("anilist_id")
                    else (
                        "mal" if show.get("mal_id") else ("tmdb" if show.get("tmdb_id") else "tvdb")
                    )
                )
            )
            infotag.setUniqueIDs(ids, primary)
        if show.get("uniqueids"):
            try:
                uid = json.loads(show["uniqueids"])
                if uid.get("imdb"):
                    infotag.setUniqueIDs({"imdb": uid["imdb"]}, "imdb")
            except (ValueError, TypeError):
                pass
        if show.get("mpaa"):
            infotag.setMpaa(show["mpaa"])
        if show.get("status"):
            infotag.setInfoLabel("status", show["status"])
        if show.get("type"):
            infotag.setInfoLabel("type", show["type"])
        if show.get("original_language"):
            infotag.setInfoLabel("original_language", show["original_language"])
        if show.get("in_production"):
            infotag.setInfoLabel("in_production", "Yes")
        if show.get("languages"):
            infotag.setInfoLabel("languages", show["languages"])
        if show.get("networks"):
            infotag.setInfoLabel("networks", show["networks"])
        if show.get("popularity") is not None:
            infotag.setInfoLabel("popularity", str(show["popularity"]))
        if show.get("spoken_languages"):
            infotag.setInfoLabel("spoken_languages", show["spoken_languages"])
        if show.get("last_air_date"):
            infotag.setInfoLabel("last_air_date", show["last_air_date"])
        if show.get("next_episode_to_air"):
            infotag.setInfoLabel("next_episode_to_air", show["next_episode_to_air"])
        if show.get("number_of_episodes") is not None:
            infotag.setInfoLabel("number_of_episodes", str(show["number_of_episodes"]))
        if show.get("homepage"):
            infotag.setInfoLabel("homepage", show["homepage"])
        if show.get("created_by"):
            infotag.setInfoLabel("created_by", show["created_by"])
        if show.get("content_ratings"):
            infotag.setInfoLabel("content_ratings", show["content_ratings"])

        art = _parse_artwork(show)
        if art:
            listitem.setArt(art)
        _expose_available_art(listitem, show)

        cast_raw = show.get("cast")
        if cast_raw:
            try:
                cast_list = json.loads(cast_raw) if isinstance(cast_raw, str) else cast_raw
                actors = [
                    xbmc.Actor(
                        c.get("name", "") if isinstance(c, dict) else "",
                        c.get("role", "") if isinstance(c, dict) else "",
                        c.get("order", 0) if isinstance(c, dict) else 0,
                        c.get("thumbnail", "") if isinstance(c, dict) else "",
                    )
                    for c in (cast_list or [])
                    if isinstance(c, dict)
                ]
                if actors:
                    infotag.setCast(actors)
            except (ValueError, TypeError):
                pass

        # Properties
        listitem.setProperty("tmdb_id", str(show.get("tmdb_id") or ""))
        listitem.setProperty("tvdb_id", str(show.get("tvdb_id") or ""))
        if show.get("anime"):
            listitem.setProperty("anime", str(show["anime"]))
        # AniDB is primary UniqueID for anime, then AniList, MAL, TMDB, TVDB
        if show.get("anidb_id"):
            listitem.setProperty("UniqueID.anidb", str(show["anidb_id"]))
        if show.get("anilist_id"):
            listitem.setProperty("UniqueID.anilist", str(show["anilist_id"]))
        if show.get("mal_id"):
            listitem.setProperty("UniqueID.mal", str(show["mal_id"]))
        if show.get("tmdb_id"):
            listitem.setProperty("UniqueID.tmdb", str(show["tmdb_id"]))
        if show.get("tvdb_id"):
            listitem.setProperty("UniqueID.tvdb", str(show["tvdb_id"]))
        if show.get("year"):
            listitem.setProperty("year", str(show["year"]))
        if show.get("mpaa"):
            listitem.setProperty("mpaa", show["mpaa"])
        if show.get("trailer"):
            listitem.setProperty("trailer", show["trailer"])
        if show.get("collection"):
            try:
                coll = json.loads(show["collection"])
                if coll.get("name"):
                    listitem.setProperty("collection", coll["name"])
            except (ValueError, TypeError):
                pass

        # Browse into seasons of this show
        seasons_url = build_url(base_url, action="browse_seasons", show_tmdb_id=str(show["id"]))
        listitem.setProperty("IsFolder", "true")

        xbmcplugin.addDirectoryItem(
            handle=addon_handle,
            url=seasons_url,
            listitem=listitem,
            isFolder=True,
        )

        show_count += 1

    log(f"browse_tvshows(): added {show_count} shows")

    xbmcplugin.endOfDirectory(addon_handle, succeeded=True)


def browse_seasons(addon_handle, base_url, show_tmdb_id_str):
    """List all seasons of a TV show."""
    log(f"browse_seasons(): show_tmdb_id={show_tmdb_id_str}")
    show_tmdb_id = int(show_tmdb_id_str)
    db_manager = get_database()
    try:
        show = db_manager.get_tvshow(tmdb_id=show_tmdb_id)
        if show:
            seasons = db_manager.list_seasons(show["id"])
        else:
            seasons = []
    finally:
        db_manager.close_all()

    if not show:
        notify_error("TV show not found")
        xbmcplugin.endOfDirectory(addon_handle, succeeded=True)
        return

    listitem = xbmcgui.ListItem(show["title"])
    infotag = listitem.getVideoInfoTag()
    infotag.setMediaType("tvshow")
    infotag.setTitle(show["title"])
    if show.get("plot"):
        infotag.setPlot(show["plot"])
    if show.get("poster_url"):
        listitem.setArt({"poster": show["poster_url"], "thumb": show["poster_url"]})
    xbmcplugin.addDirectoryItem(
        handle=addon_handle,
        url="",
        listitem=listitem,
        isFolder=False,
    )

    xbmcplugin.setContent(addon_handle, "seasons")
    xbmcplugin.addSortMethod(addon_handle, xbmcplugin.SORT_METHOD_LABEL)

    season_count = 0
    for season in seasons:
        season_num = season["season"]
        season_count += 1
        season_title = season.get("title") or f"Season {season_num}"
        listitem = xbmcgui.ListItem(season_title)
        infotag = listitem.getVideoInfoTag()
        infotag.setMediaType("season")
        infotag.setTitle(season_title)
        if season.get("plot"):
            infotag.setPlot(season["plot"])
        if season.get("episode_count") is not None:
            infotag.setInfoLabel("episodecount", str(season["episode_count"]))
        if season.get("poster_url"):
            listitem.setArt({"thumb": season["poster_url"], "poster": season["poster_url"]})
        elif show.get("poster_url"):
            listitem.setArt({"thumb": show["poster_url"]})

        # Browse into episodes of this season
        episodes_url = build_url(
            base_url,
            action="browse_episodes",
            show_tmdb_id=str(show_tmdb_id),
            season=str(season_num),
        )
        listitem.setProperty("IsFolder", "true")

        xbmcplugin.addDirectoryItem(
            handle=addon_handle,
            url=episodes_url,
            listitem=listitem,
            isFolder=True,
        )

    if season_count == 0:
        log(f"browse_seasons(): no seasons found for show_tmdb_id={show_tmdb_id}")

    log(f"browse_seasons(): added {season_count} seasons for show_tmdb_id={show_tmdb_id}")

    xbmcplugin.endOfDirectory(addon_handle, succeeded=True)


def browse_episodes(addon_handle, base_url, show_tmdb_id_str, season_str):
    """List all episodes of a season."""
    log(f"browse_episodes(): show_tmdb_id={show_tmdb_id_str} season={season_str}")
    show_tmdb_id = int(show_tmdb_id_str)
    season = int(season_str)
    db_manager = get_database()
    try:
        show = db_manager.get_tvshow(tmdb_id=show_tmdb_id)
        if show:
            episodes = db_manager.list_episodes(show["id"], season)
        else:
            episodes = []
    finally:
        db_manager.close_all()

    if not show:
        notify_error("TV show not found")
        xbmcplugin.endOfDirectory(addon_handle, succeeded=True)
        return

    listitem = xbmcgui.ListItem(show["title"])
    infotag = listitem.getVideoInfoTag()
    infotag.setMediaType("tvshow")
    infotag.setTitle(show["title"])
    if show.get("poster_url"):
        listitem.setArt({"thumb": show["poster_url"]})
    xbmcplugin.addDirectoryItem(
        handle=addon_handle,
        url="",
        listitem=listitem,
        isFolder=False,
    )

    xbmcplugin.setContent(addon_handle, "episodes")
    xbmcplugin.addSortMethod(addon_handle, xbmcplugin.SORT_METHOD_LABEL)

    ep_count = 0
    for ep in episodes:
        ep_num = ep["episode"]
        ep_count += 1
        listitem = xbmcgui.ListItem(
            "S{:02d}E{:02d} {}".format(season, ep_num, ep.get("title") or "")
        )
        infotag = listitem.getVideoInfoTag()
        infotag.setMediaType("episode")
        infotag.setTitle(ep.get("title") or f"S{season:02d}E{ep_num:02d}")
        infotag.setSeason(season)
        infotag.setEpisode(ep_num)
        if ep.get("plot"):
            infotag.setPlot(ep["plot"])
        if ep.get("rating") is not None:
            infotag.setUserRating(round(ep["rating"]))
        if ep.get("air_date"):
            infotag.setPremiered(ep["air_date"])
        if ep.get("runtime") is not None:
            infotag.setDuration(int(ep["runtime"]))
        if ep.get("episode_type"):
            infotag.setInfoLabel("episode_type", ep["episode_type"])
        if ep.get("production_code"):
            infotag.setInfoLabel("production_code", ep["production_code"])

        # Artwork
        art = {}
        if ep.get("poster_url"):
            art["thumb"] = ep["poster_url"]
            art["poster"] = ep["poster_url"]
        if ep.get("backdrop_url"):
            art["fanart"] = ep["backdrop_url"]
        if art:
            listitem.setArt(art)

        # Cast (guest stars)
        ep_cast_raw = ep.get("cast")
        if ep_cast_raw:
            try:
                ep_cast_list = (
                    json.loads(ep_cast_raw) if isinstance(ep_cast_raw, str) else ep_cast_raw
                )
                actors = [
                    xbmc.Actor(
                        c.get("name", "") if isinstance(c, dict) else "",
                        c.get("role", "") if isinstance(c, dict) else "",
                        c.get("order", 0) if isinstance(c, dict) else 0,
                        c.get("thumbnail", "") if isinstance(c, dict) else "",
                    )
                    for c in (ep_cast_list or [])
                    if isinstance(c, dict)
                ]
                if actors:
                    infotag.setCast(actors)
            except (ValueError, TypeError):
                pass

        if ep.get("writers"):
            infotag.setWriters(ep["writers"].split(", "))
        if ep.get("directors"):
            infotag.setDirectors(ep["directors"].split(", "))

        # Playable: route through play_episode action
        play_url = build_url(
            base_url,
            action="play_episode",
            show_tmdb_id=str(show_tmdb_id),
            season=str(season),
            episode=str(ep_num),
        )
        listitem.setProperty("IsPlayable", "true")
        listitem.setProperty("UniqueID.tmdb", str(show.get("tmdb_id") or ""))

        xbmcplugin.addDirectoryItem(
            handle=addon_handle,
            url=play_url,
            listitem=listitem,
            isFolder=False,
        )

    log(
        f"browse_episodes(): added {ep_count} episodes for show_tmdb_id={show_tmdb_id} season={season}"
    )

    xbmcplugin.endOfDirectory(addon_handle, succeeded=True)


def play_episode(addon_handle, show_tmdb_id_str, season_str, episode_str):
    """Play a TV episode by show TMDB id, season, and episode number."""
    log(
        f"play_episode(): show_tmdb_id={show_tmdb_id_str} season={season_str} episode={episode_str}"
    )
    show_tmdb_id = int(show_tmdb_id_str)
    season = int(season_str)
    episode = int(episode_str)

    db_manager = get_database()
    try:
        ep = db_manager.get_episode(show_id=show_tmdb_id, season=season, episode=episode)
        show = db_manager.get_tvshow(tmdb_id=show_tmdb_id)
    finally:
        db_manager.close_all()

    if not ep or not ep["url"]:
        log(
            f"play_episode(): episode not found or no url for show={show_tmdb_id} s{season} e{episode}"
        )
        notify_error("No playable source for episode")
        xbmcplugin.setResolvedUrl(addon_handle, False, xbmcgui.ListItem())
        return

    listitem = xbmcgui.ListItem(ep.get("title") or f"S{season:02d}E{episode:02d}", path=ep["url"])
    listitem.setMimeType("video/*")
    listitem.setProperty("IsPlayable", "true")
    infotag = listitem.getVideoInfoTag()
    infotag.setMediaType("episode")
    infotag.setTitle(ep.get("title") or f"S{season:02d}E{episode:02d}")
    infotag.setSeason(season)
    infotag.setEpisode(episode)
    if ep.get("plot"):
        infotag.setPlot(ep["plot"])
    if ep.get("rating") is not None:
        infotag.setUserRating(round(ep["rating"]))
    if ep.get("air_date"):
        infotag.setPremiered(ep["air_date"])

    log(
        "play_episode(): playing {} S{:02d}E{:02d} from {}".format(
            ep.get("title", "unknown"), season, episode, ep["url"]
        )
    )

    # Artwork
    art = {}
    if ep.get("poster_url"):
        art["thumb"] = ep["poster_url"]
        art["poster"] = ep["poster_url"]
    if ep.get("backdrop_url"):
        art["fanart"] = ep["backdrop_url"]
    if art:
        listitem.setArt(art)

    if show and show.get("tmdb_id"):
        infotag.setUniqueIDs({"tmdb": str(show["tmdb_id"])}, "tmdb")

    log("Playing episode S{:02d}E{:02d} from {}".format(season, episode, ep["url"]))
    xbmcplugin.setResolvedUrl(addon_handle, True, listitem)


def main():
    addon_handle = int(sys.argv[1])
    base_url = sys.argv[0]
    args = parse_args(sys.argv[2] if len(sys.argv) > 2 else "")

    action = args.get("action", "browse")
    log(
        f"main() called: addon_handle={addon_handle} base_url={base_url} action={action} args={args}",
    )

    if action == "play":
        tmdb_id = args.get("tmdb_id")
        media_id = args.get("media_id")
        year = args.get("year")
        if tmdb_id or (media_id and year):
            play(addon_handle, tmdb_id or "", media_id or "", year or "")
        else:
            xbmcplugin.setResolvedUrl(addon_handle, False, xbmcgui.ListItem())

    elif action == "play_episode":
        show_tmdb_id = args.get("show_tmdb_id")
        season = args.get("season")
        episode = args.get("episode")
        if show_tmdb_id and season and episode:
            play_episode(addon_handle, show_tmdb_id, season, episode)
        else:
            xbmcplugin.setResolvedUrl(addon_handle, False, xbmcgui.ListItem())

    elif action == "index":
        index(addon_handle, base_url)

    elif action == "browse_movies":
        browse_movies(addon_handle, base_url)

    elif action == "doctor":
        from resources.lib.doctor import run_doctor

        run_doctor()

    elif action == "browse_tv":
        browse_tvshows(addon_handle, base_url)

    elif action == "browse_seasons":
        show_tmdb_id = args.get("show_tmdb_id")
        if show_tmdb_id:
            browse_seasons(addon_handle, base_url, show_tmdb_id)
        else:
            xbmcplugin.endOfDirectory(addon_handle, succeeded=True)

    elif action == "browse_episodes":
        show_tmdb_id = args.get("show_tmdb_id")
        season = args.get("season")
        if show_tmdb_id and season:
            browse_episodes(addon_handle, base_url, show_tmdb_id, season)
        else:
            xbmcplugin.endOfDirectory(addon_handle, succeeded=True)

    elif action == "open_settings":
        ADDON.openSettings()

    elif action == "force_stop_indexing":
        force_stop_indexing(addon_handle, base_url)

    else:
        # Browse root: optionally kick off background indexing, then show
        # Movies and Shows folders (populated live by background indexing).
        proceed = maybe_prompt_indexing(addon_handle, base_url)
        if proceed:
            maybe_index_on_start(addon_handle, base_url)
        browse(addon_handle, base_url)


if __name__ == "__main__":
    main()

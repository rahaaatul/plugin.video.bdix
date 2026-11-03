"""
BDIX - Kodi Omega Add-on Entry Point

Phase 1: Local library database deduped by TMDB ID.
- Browse: lists indexed movies from the local SQLite database
- Play:  looks up TMDB id, selects a source per setting, resolves to direct URL
- Index: crawls configured BDIX h5ai servers and populates the database

Designed to work side-by-side with TMDb Helper:
  Runscript(plugin.video.themoviedb.helper,play=movie,tmdb_id=...,imdb_id=...)
  routes here via this addon's play action.
"""

import json
import sys
import threading
import time
import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs
from pathlib import Path
from urllib.parse import quote, unquote

from resources.lib.core.http import HttpClient
from resources.lib.core.library import _parse_artwork, movie_to_item, select_source
from resources.lib.core.matcher import match_filename
from resources.lib.core.schedule import is_scrape_due
from resources.lib.core.settings import (
    get_setting as _get_setting,
)
from resources.lib.core.settings import (
    get_setting_int as _get_setting_int,
)
from resources.lib.db.manager import DatabaseManager
from resources.lib.scrape.pipelines.universal_pipeline import run_universal_pipeline as run_scrape
from resources.lib.scrape.pipelines.universal_pipeline import (
    run_universal_pipeline as run_scrape_all,
)
from resources.lib.scrape.pipelines.universal_pipeline import (
    run_universal_pipeline as run_scrape_tv,
)
from resources.lib.scrape.providers import get_movie_servers as _prov_movie_servers
from resources.lib.scrape.providers import get_tv_servers as _prov_tv_servers

ADDON = xbmcaddon.Addon()
ADDON_ID = ADDON.getAddonInfo("id")
ADDON_NAME = ADDON.getAddonInfo("name")
DB_PATH = xbmcvfs.translatePath("special://temp/plugin.video.bdix")

xbmc.log(
    "BDIX: addon.py module loaded, id={} name={} version={}".format(ADDON_ID, ADDON_NAME, ADDON.getAddonInfo("version")),
    xbmc.LOGINFO,
)


def log(msg, level=xbmc.LOGINFO):
    xbmc.log(f"{ADDON_ID}: {msg}", level)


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
    """Return movie server URLs sourced from providers."""
    return list(_prov_movie_servers())


def get_tv_servers():
    """Return TV show server URLs sourced from providers."""
    return list(_prov_tv_servers())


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

    if notification_msg:
        if isinstance(stats, dict):
            xbmcgui.Dialog().notification(
                ADDON_NAME,
                notification_msg
                % (
                    stats.get("movies_stored", 0),
                    stats.get("sources_added", 0),
                ),
                xbmcgui.NOTIFICATION_INFO,
                5000,
            )
        else:
            xbmcgui.Dialog().notification(
                ADDON_NAME,
                notification_msg % stats,
                xbmcgui.NOTIFICATION_INFO,
                5000,
            )

    for err in stats.get("errors", []):
        xbmc.log(f"BDIX indexing error: {err}", xbmc.LOGERROR)

    if on_complete:
        on_complete(stats)

    return result


def index(addon_handle, base_url):
    """Manual index action: crawl all servers, populate DB, then browse.

    Runs the scrape on a background thread so the progress dialog stays
    responsive and the user can cancel.  ``run_scrape`` reports progress via
    ``progress_callback`` and checks ``abort`` between servers.
    When called as a script (addon_handle == -1), runs synchronously so the
    scrape completes before the script exits.
    """
    log(f"index() called: base_url={base_url}")
    limit = get_setting_int("scrape_limit", 0)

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

        log("index(): calling run_scrape()")
        ADDON.setSetting("scrape_in_progress", "true")
        try:
            stats = run_scrape(
                http_client=http_client,
                db_manager=db_manager,
                servers=servers,
                matcher=match_filename,
                limit=limit,
                progress_callback=None,
                abort=abort_cb,
            )
        finally:
            db_manager.close_all()
            ADDON.setSetting("scrape_in_progress", "false")

        movie_stats = stats.get(
            "movie_stats",
            {
                "servers_scraped": 0,
                "videos_found": 0,
                "movies_stored": 0,
                "sources_added": 0,
                "errors": [],
            },
        )
        xbmcgui.Dialog().notification(
            ADDON_NAME,
            "Indexing complete: {} movies, {} sources".format(
                movie_stats["movies_stored"], movie_stats["sources_added"]  # pyrefly: ignore[bad-index]
            ),
            xbmcgui.NOTIFICATION_INFO,
            5000,
        )
        for err in movie_stats.get("errors", []):  # pyrefly: ignore[missing-attribute, not-iterable]
            xbmc.log(f"BDIX movie indexing error: {err}", xbmc.LOGERROR)
        _mark_scrape_complete(movie_stats)
        browse_movies(addon_handle, base_url)
        return

    def thread_target(abort_cb, progress, result):
        def progress_cb(servers_scraped, videos_found, movies_stored, sources_added):
            if videos_found > 0:
                progress["percent"] = min(100, int(movies_stored * 100 / videos_found))
            elif servers:
                progress["percent"] = min(100, servers_scraped * 100 // len(servers))

        try:
            stats = run_scrape(
                http_client=http_client,
                db_manager=db_manager,
                servers=servers,
                matcher=match_filename,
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
    index_on_start = get_setting("scrape_on_start") == "true"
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
        ADDON.getSetting("scrape_interval_type") or "hours",
        get_setting_int("scrape_interval_value", 6),
    )
    return due, reason


def _run_background_index(addon_handle, base_url):
    """Run startup indexing on a daemon thread and show notifications instead of a dialog.

    The addon root view (Movies/Shows folders) is rendered immediately, and the
    background indexing populates the databases so items appear as they are found.
    A simple notification is shown every time new movies or shows are added,
    and the open container is refreshed at the end so they show up live.
    Indexing aborts if Kodi requests shutdown (xbmc.Monitor.abortRequested).
    """
    log("_run_background_index(): starting background indexing")
    limit = get_setting_int("scrape_limit", 0)

    # Create a Kodi Monitor to check for abort/shutdown requests.
    # xbmc.abortRequested() does not exist as a module-level function;
    # use xbmc.Monitor().abortRequested() instead.
    monitor = xbmc.Monitor()

    movie_servers = get_servers()
    tv_servers = get_tv_servers()
    http_client = HttpClient(delay=get_setting_int("request_delay", 0))
    db_manager = get_database()
    log(
        f"_run_background_index(): movie_servers={movie_servers} tv_servers={tv_servers} db_path={DB_PATH}"
    )

    # Track cumulative counts to compute deltas per progress callback.
    progress = {
        "movies_stored": 0,
        "shows_found": 0,
        "episodes_stored": 0,
    }

    def _notify_new_movie(title, year):
        """Show a notification for each movie added."""
        try:
            label = f"Added {title} ({year})" if year else f"Added {title}"
            xbmcgui.Dialog().notification(
                ADDON_NAME,
                label,
                xbmcgui.NOTIFICATION_INFO,
                3000,
            )
        except OSError as exc:
            xbmc.log(f"BDIX: live notification failed: {exc}", xbmc.LOGWARNING)

    def _movie_progress_cb(
        servers_scraped,
        videos_found,
        movies_stored,
        sources_added,
        title=None,
        year=None,
    ):
        progress["movies_stored"] = movies_stored
        if title:
            _notify_new_movie(title, year)

    def _notify_new_show(show_title, season, episode):
        """Show a notification for each TV episode added."""
        try:
            label = f"Added {show_title}"
            if season is not None and episode is not None:
                label = f"Added {show_title} S{season:02d}E{episode:02d}"
            xbmcgui.Dialog().notification(
                ADDON_NAME,
                label,
                xbmcgui.NOTIFICATION_INFO,
                3000,
            )
        except OSError as exc:
            xbmc.log(f"BDIX: live notification failed: {exc}", xbmc.LOGWARNING)

    def _tv_progress_cb(
        servers_scraped,
        shows_found,
        seasons_added,
        episodes_stored,
        show_title=None,
        season=None,
        episode=None,
    ):
        progress["shows_found"] = shows_found
        progress["episodes_stored"] = episodes_stored
        if show_title:
            _notify_new_show(show_title, season, episode)

    def abort_cb():
        return monitor.abortRequested()

    def thread_target():
        log("_run_background_index(): thread started")
        # Mark scrape as in-progress (not yet complete)
        ADDON.setSetting("scrape_complete", "false")
        ADDON.setSetting("scrape_in_progress", "true")
        try:
            stats = run_scrape_all(
                http_client=http_client,
                db_manager=db_manager,
                movie_servers=movie_servers,
                tv_servers=tv_servers,
                matcher=match_filename,
                limit=limit,
                progress_callback=None,
                abort=abort_cb,
                movie_progress_callback=_movie_progress_cb,
                tv_progress_callback=_tv_progress_cb,
            )
        finally:
            db_manager.close_all()

        if monitor.abortRequested():
            log("_run_background_index(): aborted by Kodi shutdown")
            ADDON.setSetting("scrape_in_progress", "false")
            return

        # Determine if scrape completed successfully (no fatal errors)
        movie_stats = stats.get(
            "movie_stats",
            {
                "servers_scraped": 0,
                "videos_found": 0,
                "movies_stored": 0,
                "sources_added": 0,
                "errors": [],
            },
        )
        tv_stats = stats.get(
            "tv_stats",
            {
                "servers_scraped": 0,
                "shows_found": 0,
                "seasons_added": 0,
                "episodes_stored": 0,
                "errors": [],
            },
        )

        scrape_complete = not movie_stats.get("errors") and not tv_stats.get("errors")
        ADDON.setSetting("scrape_complete", "true" if scrape_complete else "false")

        if scrape_complete:
            ADDON.setSetting("last_scrape", str(time.time()))

        xbmc.log(
            "BDIX: background indexing done: {} movies, {} shows, {} episodes".format(
                movie_stats["movies_stored"],
                tv_stats["shows_found"],
                tv_stats["episodes_stored"],
            ),
            xbmc.LOGDEBUG,
        )

        for err in movie_stats.get("errors", []):  # pyrefly: ignore[missing-attribute, not-iterable]
            xbmc.log(f"BDIX background indexing error: {err}", xbmc.LOGERROR)
        for err in tv_stats.get("errors", []):  # pyrefly: ignore[missing-attribute, not-iterable]
            xbmc.log(f"BDIX background TV indexing error: {err}", xbmc.LOGERROR)

        # Final completion notification with totals.
        xbmcgui.Dialog().notification(
            ADDON_NAME,
            "Background indexing complete: {} movies, {} shows, {} episodes".format(
                movie_stats["movies_stored"],
                tv_stats["shows_found"],
                tv_stats["episodes_stored"],
            ),
            xbmcgui.NOTIFICATION_INFO,
            10000,
        )

        # Refresh the open container so newly indexed items show up live.
        try:
            xbmc.executebuiltin("Container.Refresh")
        except OSError as exc:
            xbmc.log(f"BDIX: Container.Refresh failed: {exc}", xbmc.LOGWARNING)

    thread = threading.Thread(target=thread_target, daemon=True)
    thread.start()

    xbmcgui.Dialog().notification(
        ADDON_NAME,
        "Indexing started in background. Movies and Shows folders will populate as indexing runs.",
        xbmcgui.NOTIFICATION_INFO,
        5000,
    )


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
        movies = db_manager.list_movies()
    finally:
        db_manager.close_all()

    log(f"browse_movies(): found {len(movies)} movies in DB")

    xbmcplugin.setContent(addon_handle, "movies")
    xbmcplugin.addSortMethod(addon_handle, xbmcplugin.SORT_METHOD_TITLE)
    xbmcplugin.addSortMethod(addon_handle, xbmcplugin.SORT_METHOD_VIDEO_YEAR)

    playable_count = 0
    for movie in movies:
        item = movie_to_item(movie)
        if not item["is_playable"]:
            continue
        playable_count += 1

        listitem = xbmcgui.ListItem(item["title"])
        infotag = listitem.getVideoInfoTag()
        infotag.setTitle(item["title"])
        if item.get("original_title"):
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
        if item.get("premiered"):
            infotag.setPremiered(item["premiered"])
        if item.get("rating") is not None:
            infotag.setUserRating(round(item["rating"]))
        if item.get("runtime") is not None:
            infotag.setDuration(int(item["runtime"]))
        if item.get("vote_count") is not None:
            infotag.setTop250(0)  # placeholder; top250 is a different field
        if item.get("rating") is not None:
            infotag.setRatings(
                {
                    "themoviedb": (
                        float(item["rating"] or 0),
                        int(item.get("vote_count") or 0),
                    )
                },
                "themoviedb",
            )
        if item.get("real_tmdb_id"):
            infotag.setUniqueIDs({"tmdb": str(item["real_tmdb_id"])}, "tmdb")
        if item.get("uniqueids"):
            try:
                uid = json.loads(item["uniqueids"])
                if uid.get("imdb"):
                    infotag.setUniqueIDs({"imdb": uid["imdb"]}, "imdb")
            except (ValueError, TypeError):
                pass
        if item.get("mpaa"):
            infotag.setMpaa(item["mpaa"])

        art = _parse_artwork(item)
        if art:
            listitem.setArt(art)

        # Expose TMDB id so Kodi/TMDb Helper can match this item
        listitem.setProperty("tmdb_id", str(item.get("tmdb_id") or ""))
        if item.get("real_tmdb_id"):
            listitem.setProperty("UniqueID.tmdb", str(item["real_tmdb_id"]))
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
        play_url = build_url(base_url, action="play", tmdb_id=str(item["id"]))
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

    # Movies folder
    movies_url = build_url(base_url, action="browse_movies")
    movies_icon = xbmcvfs.translatePath(
        str(Path(ADDON.getAddonInfo("path")) / "resources" / "icons" / "movies.png")
    )
    movies_item = xbmcgui.ListItem("Movies")
    movies_item.setProperty("IsFolder", "true")
    movies_item.setArt(
        {"icon": movies_icon, "thumb": movies_icon, "poster": movies_icon}
    )
    # Context menu: update movies database
    update_movies_url = build_url(base_url, action="index")
    movies_item.addContextMenuItems(
        [("Update Movies Database", f"RunPlugin({update_movies_url})")]
    )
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
    # Context menu: update shows database
    update_tv_url = build_url(base_url, action="index_tv")
    shows_item.addContextMenuItems(
        [("Update Shows Database", f"RunPlugin({update_tv_url})")]
    )
    xbmcplugin.addDirectoryItem(
        handle=addon_handle,
        url=shows_url,
        listitem=shows_item,
        isFolder=True,
    )

    # Settings item
    settings_url = build_url(base_url, action="open_settings")
    settings_icon = xbmcvfs.translatePath(
        str(Path(ADDON.getAddonInfo("path")) / "resources" / "icons" / "settings.png")
    )
    settings_item = xbmcgui.ListItem("Settings")
    settings_item.setArt(
        {"icon": settings_icon, "thumb": settings_icon, "poster": settings_icon}
    )
    xbmcplugin.addDirectoryItem(
        handle=addon_handle,
        url=settings_url,
        listitem=settings_item,
        isFolder=False,
    )

    xbmcplugin.endOfDirectory(addon_handle, succeeded=True)


def play(addon_handle, tmdb_id_str):
    """Resolve a movie by TMDB id to a direct playable URL."""
    log(f"play(): resolving tmdb_id={tmdb_id_str}")
    tmdb_id = int(tmdb_id_str)

    db_manager = get_database()
    try:
        movie = db_manager.get_movie(tmdb_id=tmdb_id)
    finally:
        db_manager.close_all()

    if not movie:
        log(f"play(): movie tmdb_id={tmdb_id} not found in DB")
        xbmcgui.Dialog().notification(
            ADDON_NAME,
            "Movie not found",
            xbmcgui.NOTIFICATION_ERROR,
            5000,
        )
        xbmcplugin.setResolvedUrl(addon_handle, False, xbmcgui.ListItem())
        return

    if not movie["sources"]:
        log(f"play(): movie tmdb_id={tmdb_id} found but has no sources")
        xbmcgui.Dialog().notification(
            ADDON_NAME,
            "No playable source for {}".format(movie.get("title", "unknown")),
            xbmcgui.NOTIFICATION_ERROR,
            5000,
        )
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
        xbmcgui.Dialog().notification(
            ADDON_NAME,
            "No TV shows in library. Run TV indexing from settings.",
            xbmcgui.NOTIFICATION_INFO,
            5000,
        )

    xbmcplugin.setContent(addon_handle, "tvshows")
    xbmcplugin.addSortMethod(addon_handle, xbmcplugin.SORT_METHOD_TITLE)

    show_count = 0
    for show in shows:
        listitem = xbmcgui.ListItem(show["title"])
        infotag = listitem.getVideoInfoTag()
        infotag.setMediaType("tvshow")
        infotag.setTitle(show["title"])
        if show.get("original_title"):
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
        if show.get("premiered"):
            infotag.setPremiered(show["premiered"])
        if show.get("rating") is not None:
            infotag.setUserRating(round(show["rating"]))
        if show.get("vote_count") is not None:
            infotag.setTop250(0)
        infotag.setRatings(
            {
                "themoviedb": (
                    float(show["rating"] or 0),
                    int(show.get("vote_count") or 0),
                )
            },
            "themoviedb",
        )
        if show.get("real_tmdb_id"):
            infotag.setUniqueIDs({"tmdb": str(show["real_tmdb_id"])}, "tmdb")
        if show.get("uniqueids"):
            try:
                uid = json.loads(show["uniqueids"])
                if uid.get("imdb"):
                    infotag.setUniqueIDs({"imdb": uid["imdb"]}, "imdb")
            except (ValueError, TypeError):
                pass
        if show.get("mpaa"):
            infotag.setMpaa(show["mpaa"])

        art = _parse_artwork(show)
        if art:
            listitem.setArt(art)

        # Properties
        listitem.setProperty("tmdb_id", str(show["tmdb_id"]))
        if show.get("real_tmdb_id"):
            listitem.setProperty("UniqueID.tmdb", str(show["real_tmdb_id"]))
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
        seasons_url = build_url(
            base_url, action="browse_seasons", show_tmdb_id=str(show["id"])
        )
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
        xbmcgui.Dialog().notification(
            ADDON_NAME,
            "TV show not found",
            xbmcgui.NOTIFICATION_ERROR,
            5000,
        )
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
        listitem = xbmcgui.ListItem(f"Season {season_num}")
        infotag = listitem.getVideoInfoTag()
        infotag.setMediaType("season")
        infotag.setTitle(f"Season {season_num}")
        if season.get("plot"):
            infotag.setPlot(season["plot"])
        if show.get("poster_url"):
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
        log(
            f"browse_seasons(): no seasons found for show_tmdb_id={show_tmdb_id}"
        )

    log(
        f"browse_seasons(): added {season_count} seasons for show_tmdb_id={show_tmdb_id}"
    )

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
        xbmcgui.Dialog().notification(
            ADDON_NAME,
            "TV show not found",
            xbmcgui.NOTIFICATION_ERROR,
            5000,
        )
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

        # Artwork
        art = {}
        if ep.get("poster_url"):
            art["thumb"] = ep["poster_url"]
            art["poster"] = ep["poster_url"]
        if ep.get("backdrop_url"):
            art["fanart"] = ep["backdrop_url"]
        if art:
            listitem.setArt(art)

        # Playable: route through play_episode action
        play_url = build_url(
            base_url,
            action="play_episode",
            show_tmdb_id=str(show_tmdb_id),
            season=str(season),
            episode=str(ep_num),
        )
        listitem.setProperty("IsPlayable", "true")
        listitem.setProperty("UniqueID.tmdb", str(show.get("real_tmdb_id") or ""))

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
        xbmcgui.Dialog().notification(
            ADDON_NAME,
            "No playable source for episode",
            xbmcgui.NOTIFICATION_ERROR,
            5000,
        )
        xbmcplugin.setResolvedUrl(addon_handle, False, xbmcgui.ListItem())
        return

    listitem = xbmcgui.ListItem(
        ep.get("title") or f"S{season:02d}E{episode:02d}", path=ep["url"]
    )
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

    if show and show.get("real_tmdb_id"):
        infotag.setUniqueIDs({"tmdb": str(show["real_tmdb_id"])}, "tmdb")

    log("Playing episode S{:02d}E{:02d} from {}".format(season, episode, ep["url"]))
    xbmcplugin.setResolvedUrl(addon_handle, True, listitem)


def index_tv(addon_handle, base_url):
    """Manual TV index action: crawl all TV servers, populate DB, then browse TV."""
    log(f"index_tv() called: base_url={base_url}")
    limit = get_setting_int("scrape_limit", 0)

    servers = get_tv_servers()
    http_client = HttpClient(delay=get_setting_int("request_delay", 0))
    db_manager = get_database()

    if addon_handle == -1:
        # Script mode: run synchronously so the scrape completes before exit.
        monitor = xbmc.Monitor()

        def abort_cb():
            return monitor.abortRequested()

        try:
            stats = run_scrape_tv(
                http_client=http_client,
                db_manager=db_manager,
                servers=servers,
                matcher=None,
                limit=limit,
                progress_callback=None,
                abort=abort_cb,
            )
        finally:
            db_manager.close_all()
            ADDON.setSetting("scrape_in_progress", "false")

        tv_stats = stats.get(
            "tv_stats",
            {
                "servers_scraped": 0,
                "shows_found": 0,
                "seasons_added": 0,
                "episodes_stored": 0,
                "errors": [],
            },
        )
        xbmcgui.Dialog().notification(
            ADDON_NAME,
            "TV Indexing complete: {} shows, {} episodes".format(
                tv_stats["shows_found"], tv_stats["episodes_stored"]  # pyrefly: ignore[bad-index]
            ),
            xbmcgui.NOTIFICATION_INFO,
            5000,
        )
        for err in tv_stats.get("errors", []):  # pyrefly: ignore[missing-attribute, not-iterable]
            xbmc.log(f"BDIX TV indexing error: {err}", xbmc.LOGERROR)
        _mark_scrape_complete(tv_stats)
        browse_tvshows(addon_handle, base_url)
        return

    def thread_target(abort_cb, progress, result):
        def progress_cb(servers_scraped, shows_found, seasons_added, episodes_stored):
            if episodes_stored > 0 and shows_found > 0:
                progress["percent"] = min(
                    100, int(episodes_stored * 100 / max(shows_found * 10, 1))
                )
            elif servers:
                progress["percent"] = min(100, servers_scraped * 100 // len(servers))

        try:
            stats = run_scrape_tv(
                http_client=http_client,
                db_manager=db_manager,
                servers=servers,
                matcher=None,
                limit=limit,
                progress_callback=progress_cb,
                abort=abort_cb,
            )
        finally:
            db_manager.close_all()
            ADDON.setSetting("scrape_in_progress", "false")
        result["stats"] = stats

    _run_indexing_with_progress(
        "Indexing TV servers...",
        thread_target,
        {
            "servers_scraped": 0,
            "shows_found": 0,
            "seasons_added": 0,
            "episodes_stored": 0,
            "errors": [],
        },
        notification_msg="TV Indexing complete: %d shows, %d episodes",
        on_complete=lambda stats: browse_tvshows(addon_handle, base_url),
    )


def index_all(addon_handle, base_url):
    """Manual index action: crawl movie AND TV servers in parallel threads.

    Each pipeline processes items sequentially (one-by-one) within itself,
    but both pipelines run concurrently so all servers are crawled at once.
    Progress dialog shows combined progress from both pipelines.
    """
    log(f"index_all() called: base_url={base_url}")
    limit = get_setting_int("scrape_limit", 0)

    movie_servers = get_servers()
    tv_servers = get_tv_servers()
    http_client = HttpClient(delay=get_setting_int("request_delay", 0))
    db_manager = get_database()

    def thread_target(abort_cb, progress, result):
        def progress_cb(movie_stats, tv_stats):
            # Combined progress: movies weighted 50%, TV weighted 50%
            movie_pct = 0
            tv_pct = 0
            if movie_stats["videos_found"] > 0:
                movie_pct = int(
                    movie_stats["movies_stored"] * 100 / movie_stats["videos_found"]
                )
            elif movie_stats["servers_scraped"] > 0:
                movie_pct = min(100, movie_stats["servers_scraped"] * 50)

            if tv_stats["episodes_stored"] > 0 and tv_stats["shows_found"] > 0:
                tv_pct = int(
                    tv_stats["episodes_stored"]
                    * 100
                    / max(tv_stats["shows_found"] * 10, 1)
                )
            elif tv_stats["servers_scraped"] > 0:
                tv_pct = min(100, tv_stats["servers_scraped"] * 50)

            progress["total_percent"] = min(100, (movie_pct + tv_pct) // 2)
            progress["movies"] = movie_stats["movies_stored"]
            progress["tv"] = tv_stats["episodes_stored"]

        try:
            stats = run_scrape_all(
                http_client=http_client,
                db_manager=db_manager,
                movie_servers=movie_servers,
                tv_servers=tv_servers,
                matcher=match_filename,
                limit=limit,
                progress_callback=progress_cb,
                abort=abort_cb,
            )
        finally:
            db_manager.close_all()
            ADDON.setSetting("scrape_in_progress", "false")
        result["stats"] = stats

    result = _run_indexing_with_progress(
        "Indexing all servers...",
        thread_target,
        {},
    )

    stats = result.get("stats", {})
    movie_stats = stats
    tv_stats = stats.get(
        "tv_stats",
        {
            "servers_scraped": 0,
            "shows_found": 0,
            "seasons_added": 0,
            "episodes_stored": 0,
            "errors": [],
        },
    )

    # Show combined summary
    xbmcgui.Dialog().notification(
        ADDON_NAME,
        "Indexing complete: {} movies, {} shows, {} episodes".format(
            movie_stats["movies_stored"],
            tv_stats["shows_found"],
            tv_stats["episodes_stored"],
        ),
        xbmcgui.NOTIFICATION_INFO,
        5000,
    )

    for err in movie_stats.get("errors", []):
        xbmc.log(f"BDIX movie indexing error: {err}", xbmc.LOGERROR)
    for err in tv_stats.get("errors", []):
        xbmc.log(f"BDIX TV indexing error: {err}", xbmc.LOGERROR)
    _mark_scrape_complete(
        {
            "errors": movie_stats.get("errors", []) + tv_stats.get("errors", []),
        }
    )

    # After index, show movie browse (user can then browse TV separately)
    browse_movies(addon_handle, base_url)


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
        if tmdb_id:
            play(addon_handle, tmdb_id)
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

    elif action == "index_tv":
        index_tv(addon_handle, base_url)

    elif action == "browse_movies":
        browse_movies(addon_handle, base_url)

    elif action == "index_all":
        index_all(addon_handle, base_url)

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

    else:
        # Browse root: optionally kick off background indexing, then show
        # Movies and Shows folders (populated live by background indexing).
        maybe_index_on_start(addon_handle, base_url)
        browse(addon_handle, base_url)


if __name__ == "__main__":
    main()

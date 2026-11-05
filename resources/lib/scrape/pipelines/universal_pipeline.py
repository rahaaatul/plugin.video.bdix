"""Universal pipeline: routes items by media_class at runtime."""

import hashlib
import json
import sqlite3
import xbmc

from resources.lib.core.extract import _extract_path_year
from resources.lib.core.telemetry import log, log_exception
from resources.lib.metadata.updater import update_movie_metadata, update_show_metadata
from resources.lib.scrape.providers.registry import registry


def run_universal_pipeline(
    http_client,
    db_manager,
    servers=None,
    providers=None,
    limit=0,
    abort=None,
    progress_callback=None,
    movie_progress_callback=None,
    tv_progress_callback=None,
    tmdb_client=None,
    addon=None,
    **kwargs,
):
    stats = {
        "servers_scraped": 0,
        "videos_found": 0,
        "movies_stored": 0,
        "sources_added": 0,
        "shows_found": 0,
        "seasons_added": 0,
        "episodes_stored": 0,
        "errors": [],
    }

    db_manager._ensure_dirs()

    movie_dbs = {}
    show_dbs = {}

    def _get_movie_db(year):
        if year not in movie_dbs:
            movie_dbs[year] = db_manager.get_movie_db(year)
        return movie_dbs[year]

    def _get_show_db(year):
        if year not in show_dbs:
            show_dbs[year] = db_manager.get_show_db(year)
        return show_dbs[year]

    def _close_all():
        for db in movie_dbs.values():
            try:
                db.close()
            except sqlite3.Error:
                pass
        for db in show_dbs.values():
            try:
                db.close()
            except sqlite3.Error:
                pass
        movie_dbs.clear()
        show_dbs.clear()

    seen_shows = {}
    seen_seasons = set()
    seen_urls = set()

    if movie_progress_callback is None:
        movie_progress_callback = progress_callback
    if tv_progress_callback is None:
        tv_progress_callback = progress_callback

    # Build plugin-server pairs: each plugin processes only its own server.
    plugin_server_pairs = []
    if servers:
        for s in servers:
            if not s:
                continue
            for plugin_class in registry.get_plugins():
                if getattr(plugin_class, "server", None) == s:
                    plugin_server_pairs.append((plugin_class, s))
                    break
            else:
                # No matching plugin; skip
                pass
    else:
        for plugin_class in registry.get_plugins():
            srv = getattr(plugin_class, "server", None)
            if srv:
                plugin_server_pairs.append((plugin_class, srv))

    for plugin_class, server_url in plugin_server_pairs:
        if not server_url:
            continue
        if abort and abort():
            stats["errors"].append(f"{server_url}: aborted by user")
            break

        # Check if module is enabled via addon settings
        if addon is not None and hasattr(plugin_class, "setting_id"):
            try:
                val = addon.getSetting(plugin_class.setting_id)
                # Missing/unmigrated settings default to enabled; only an
                # explicit "false" disables a provider.
                if val == "false":
                    continue
            except (TypeError, ValueError) as exc:
                log_exception("universal_pipeline.setting_read", exc, level=xbmc.LOGWARNING)

        stats["servers_scraped"] += 1

        plugin = plugin_class(http_client, server_url, server=server_url)

        # Broad scan: list top-level folders for incremental scanning
        try:
            for folder in plugin.broad_scan_folders(""):
                fyear = folder.get("year")
                if fyear is None:
                    continue
                try:
                    fdb = _get_movie_db(fyear)
                    fdb.upsert_scanned_folder(
                        folder_path=folder.get("rel_path", ""),
                        folder_type="folder",
                        file_count=folder.get("file_count", 0),
                        server=server_url,
                    )
                except (TypeError, ValueError, sqlite3.Error) as exc:
                    log_exception("universal_pipeline.db_upsert", exc, level=xbmc.LOGWARNING)
        except (TypeError, ValueError, sqlite3.Error) as exc:
            log_exception("universal_pipeline.db_upsert", exc, level=xbmc.LOGWARNING)

        # Single crawl pass: detect media_class at runtime, route accordingly
        try:
            for item in plugin.crawl(""):
                if abort and abort():
                    stats["errors"].append(f"{server_url}: aborted by user")
                    break
                if limit and stats["episodes_stored"] >= limit and stats["movies_stored"] >= limit:
                    break

                if not item.get("url"):
                    log("BDIX: missing url, skipping item", xbmc.LOGWARNING)
                    continue

                abs_url = item.get("url", "")
                dedup_key = hashlib.sha256(abs_url.encode()).hexdigest()
                if dedup_key in seen_urls:
                    continue
                seen_urls.add(dedup_key)

                # Detect media_class at runtime
                media_class = item.get("media_class")
                if not media_class:
                    if "season" in item or "episode" in item:
                        media_class = "show"
                    else:
                        media_class = "movie"
                    item["media_class"] = media_class
                    log(
                        "BDIX: media_class missing, inferred %s" % media_class,
                        xbmc.LOGDEBUG,
                    )

                if media_class == "show":
                    # TV show processing
                    show_title = item.get("show_title", "")
                    if not show_title:
                        log("BDIX: missing show_title, skipping item", xbmc.LOGWARNING)
                        continue

                    show_year = item.get("show_year")
                    if show_year is None:
                        show_year = _extract_path_year(item.get("path", ""))
                    season = item.get("season")
                    episode = item.get("episode")

                    show_meta = update_show_metadata(item, http_client, addon=addon)
                    if show_meta is None:
                        continue

                    tvdb_id = show_meta["tvdb_id"]
                    tmdb_id = show_meta["tmdb_id"]
                    show_details = show_meta["show_details"]

                    show_id = None
                    if show_details is not None and (tmdb_id is not None or tvdb_id is not None):
                        if show_title in seen_shows:
                            cached = seen_shows[show_title]
                            show_id = cached.get("show_id")
                        else:
                            show_db = _get_show_db(show_year)
                            show_id = show_db.upsert_tvshow(
                                tmdb_id=tmdb_id,
                                tvdb_id=tvdb_id,
                                title=show_details.get("title", show_title),
                                original_title=show_details.get("original_title"),
                                year=show_details.get("year"),
                                poster=show_details.get("poster_url"),
                                poster_url=show_details.get("poster_url"),
                                backdrop_url=show_details.get("backdrop_url"),
                                plot=show_details.get("plot"),
                                tagline=show_details.get("tagline"),
                                rating=show_details.get("rating"),
                                vote_count=show_details.get("vote_count"),
                                genres=", ".join(show_details.get("genres", [])),
                                studio=", ".join(show_details.get("studio", [])),
                                country=", ".join(show_details.get("country", [])),
                                premiered=show_details.get("premiered"),
                                mpaa=show_details.get("mpaa") or "",
                                trailer=show_details.get("trailer") or "",
                                artwork=json.dumps(show_details.get("artwork", {}))
                                if show_details.get("artwork")
                                else None,
                                collection=json.dumps(show_details.get("collection", {}))
                                if show_details.get("collection")
                                else None,
                                cast=json.dumps(show_details.get("cast", []))
                                if show_details.get("cast")
                                else None,
                                writers=", ".join(show_details.get("writers", []))
                                if show_details.get("writers")
                                else None,
                                ratings=show_meta.get("show_ratings"),
                                uniqueids=json.dumps(show_details.get("uniqueids", {}))
                                if show_details.get("uniqueids")
                                else None,
                                seasons_count=show_details.get("seasons_count"),
                                anime=show_meta["anime"],
                                anidb_id=show_meta["anidb_id"],
                                anilist_id=show_meta["anilist_id"],
                                mal_id=show_meta["mal_id"],
                            )
                            log(
                                "BDIX: show stored: {} ({}) tvdb_id={} tmdb_id={}".format(
                                    show_details.get("title", show_title),
                                    show_details.get("year"),
                                    tvdb_id,
                                    tmdb_id,
                                ),
                                xbmc.LOGDEBUG,
                            )
                            seen_shows[show_title] = {
                                "tvdb_id": tvdb_id,
                                "tmdb_id": tmdb_id,
                                "show_id": show_id,
                            }
                            stats["shows_found"] += 1

                    if show_id is None and tvdb_id is not None:
                        if show_title in seen_shows:
                            show_id = seen_shows[show_title].get("show_id")

                    if show_id is None:
                        log("BDIX: show_id missing, skipping season/episode storage", xbmc.LOGWARNING)
                        continue

                    if season is None or episode is None:
                        log("BDIX: season/episode missing, skipping episode storage", xbmc.LOGWARNING)
                        continue

                    show_db = _get_show_db(show_year)

                    season_key = (show_title, season)
                    if season_key not in seen_seasons:
                        seen_seasons.add(season_key)
                        stats["seasons_added"] += 1
                        season_details = None
                        if tmdb_id is not None:
                            try:
                                _client = tmdb_client
                                if _client is not None and hasattr(_client, "tmdb"):
                                    _client = _client.tmdb
                                if _client is None:
                                    from resources.lib.metadata.tmdb import TMDBClient

                                    _client = TMDBClient(addon=addon)
                                season_details = _client.get_season_details(tmdb_id, season)
                            except (ValueError, OSError, Exception) as exc:
                                log_exception("universal_pipeline.season_details", exc, level=xbmc.LOGWARNING)
                        season_title = (
                            season_details.get("name") if season_details else f"Season {season}"
                        )
                        season_poster = (
                            season_details.get("poster_url") if season_details else None
                        )
                        season_plot = season_details.get("overview") if season_details else None
                        show_db.upsert_season(
                            show_id=show_id,
                            season=season,
                            title=season_title,
                            poster_url=season_poster,
                            plot=season_plot,
                    )
                    log(
                        "BDIX: season stored: {} S{} tvdb_id={} tmdb_id={}".format(
                            show_title, season, tvdb_id, tmdb_id
                        ),
                        xbmc.LOGDEBUG,
                    )

                    ep_title = show_meta["ep_title"]
                    ep_plot = show_meta["ep_plot"]
                    ep_rating = show_meta["ep_rating"]
                    ep_vote_count = show_meta["ep_vote_count"]
                    ep_air_date = show_meta["ep_air_date"]
                    ep_poster_url = show_meta["ep_poster_url"]
                    ep_uniqueids = show_meta["ep_uniqueids"]
                    ep_cast = show_meta.get("ep_cast")

                    if show_id is not None:
                        show_db.upsert_episode(
                            show_id=show_id,
                            season=season,
                            episode=episode,
                            title=ep_title,
                            plot=ep_plot,
                            rating=ep_rating,
                            vote_count=ep_vote_count,
                            air_date=ep_air_date,
                            poster_url=ep_poster_url,
                            backdrop_url="",
                            url=item.get("url", ""),
                            quality=item.get("quality"),
                            uniqueids=ep_uniqueids,
                            cast=json.dumps(ep_cast) if ep_cast else None,
                            writers=show_meta.get("ep_writers"),
                        )
                        log(
                            "BDIX: episode stored: {} S{}E{} tvdb_id={} tmdb_id={}".format(
                                ep_title, season, episode, tvdb_id, tmdb_id
                            ),
                            xbmc.LOGDEBUG,
                        )
                        stats["episodes_stored"] += 1

                    if tv_progress_callback:
                        tv_progress_callback(
                            stats["servers_scraped"],
                            stats["shows_found"],
                            stats["seasons_added"],
                            stats["episodes_stored"],
                        )

                else:
                    # Movie processing
                    stats["videos_found"] += 1

                    meta = update_movie_metadata(item, http_client, tmdb_client=tmdb_client, addon=addon)
                    if meta is None:
                        log("BDIX: missing title, skipping item", xbmc.LOGWARNING)
                        continue

                    title = meta["title"]
                    year = meta["year"]
                    if year is None:
                        path_year = item.get("year") or _extract_path_year(item.get("path", ""))
                        if path_year is not None:
                            year = path_year
                            meta["year"] = year
                        else:
                            log("BDIX: missing year, skipping item", xbmc.LOGWARNING)
                            continue

                    db = _get_movie_db(year)
                    _movie_existed = db.get_movie(tmdb_id=meta["tmdb_id"]) is not None

                    movie_row_id = db.upsert_movie(
                        tmdb_id=meta["tmdb_id"],
                        tvdb_id=meta["tvdb_id"],
                        title=title,
                        original_title=None,
                        year=year,
                        poster=meta["poster_url"],
                        poster_url=meta["poster_url"],
                        backdrop_url=meta["backdrop_url"],
                        plot=meta["plot"],
                        tagline=meta["tagline"],
                        rating=meta["rating"],
                        vote_count=meta["vote_count"],
                        genres=meta["genres"],
                        studio=meta["studio"],
                        country=meta["country"],
                        runtime=meta["runtime"],
                        premiered=meta["premiered"],
                        mpaa=meta["mpaa"],
                        trailer=meta["trailer"],
                        artwork=meta["artwork"],
                        collection=meta["collection"],
                        cast=meta["cast"],
                        writers=meta.get("writers"),
                        directors=meta.get("directors"),
                        ratings=meta.get("ratings"),
                        uniqueids=meta["uniqueids"],
                        anime=meta["anime"],
                        anidb_id=meta["anidb_id"],
                        anilist_id=meta["anilist_id"],
                        mal_id=meta["mal_id"],
                    )
                    log(
                        "BDIX: movie stored: {} ({}) tmdb_id={} tvdb_id={}".format(
                            title, year, meta["tmdb_id"], meta["tvdb_id"]
                        ),
                        xbmc.LOGDEBUG,
                    )
                    stats["movies_stored"] += 1

                    _cur = db.connection.cursor()
                    _cur.execute("SELECT 1 FROM sources WHERE url=?", (item.get("url", ""),))
                    if _cur.fetchone() is None:
                        _sid = db.add_source(
                            movie_id=movie_row_id,
                            server=item.get("server", ""),
                            path=item.get("path", ""),
                            url=item.get("url", ""),
                            quality=item.get("quality"),
                        )
                        if _sid is not None:
                            log(
                                "BDIX: movie source added: {} ({}) tmdb_id={} tvdb_id={} url={}".format(
                                    title, year, meta["tmdb_id"], meta["tvdb_id"], item.get("url", "")
                                ),
                                xbmc.LOGDEBUG,
                            )
                            stats["sources_added"] += 1

                    if movie_progress_callback:
                        movie_progress_callback(
                            stats["servers_scraped"],
                            stats["videos_found"],
                            stats["movies_stored"],
                            stats["sources_added"],
                            title=title if not _movie_existed else None,
                            year=year if not _movie_existed else None,
                        )

        except (ValueError, OSError) as exc:
            msg = f"{server_url}: {exc}"
            stats["errors"].append(msg)
            log(f"BDIX service: scrape error for {server_url}: {exc}", xbmc.LOGERROR)

        if movie_progress_callback:
            movie_progress_callback(
                stats["servers_scraped"],
                stats["videos_found"],
                stats["movies_stored"],
                stats["sources_added"],
            )

    _close_all()
    return stats
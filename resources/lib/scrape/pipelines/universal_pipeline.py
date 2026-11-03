"""Universal pipeline: routes items by media_class."""

import json
import sqlite3
import xbmc

from resources.lib.core.extract import _extract_path_year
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

    # Build server list: explicit servers arg wins; otherwise fall back to
    # plugin .servers lists (plug-and-play from manifest.json).
    all_servers = []
    if servers:
        for s in servers:
            if s not in all_servers:
                all_servers.append(s)
    elif providers is not None:
        for p in providers:
            if isinstance(p, str):
                if p not in all_servers:
                    all_servers.append(p)
            elif isinstance(p, dict):
                for key in ("url", "server", "base_url", "server_url"):
                    if p.get(key) and p.get(key) not in all_servers:
                        all_servers.append(p.get(key))
                        break
    else:
        for plugin_class in registry.get_plugins():
            srvs = getattr(plugin_class, "servers", []) or []
            for s in srvs:
                if s not in all_servers:
                    all_servers.append(s)

    for server_url in all_servers:
        if not server_url:
            continue
        if abort and abort():
            stats["errors"].append(f"{server_url}: aborted by user")
            break

        stats["servers_scraped"] += 1

        # Incremental scanning: broad-scan top-level folders via every plugin.
        for plugin_class in registry.get_plugins():
            try:
                plugin = plugin_class(http_client, server_url)
                if not plugin.can_handle(server_url):
                    continue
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
                    except Exception:
                        pass
            except Exception:
                pass

        # Movies
        try:
            for plugin_class in registry.get_plugins():
                if abort and abort():
                    stats["errors"].append(f"{server_url}: aborted by user")
                    break
                if limit and stats["movies_stored"] >= limit:
                    break
                plugin = plugin_class(http_client, server_url)
                if not plugin.can_handle(server_url):
                    continue
                for item in plugin.crawl_movies(""):
                    if abort and abort():
                        stats["errors"].append(f"{server_url}: aborted by user")
                        break
                    if limit and stats["movies_stored"] >= limit:
                        break

                    stats["videos_found"] += 1

                    if not item.get("url"):
                        xbmc.log("BDIX: missing url, skipping item", xbmc.LOGWARNING)
                        continue

                    abs_url = item.get("url", "")
                    if abs_url in seen_urls:
                        continue
                    seen_urls.add(abs_url)

                    media_class = item.get("media_class")
                    if not media_class:
                        if "season" in item or "episode" in item:
                            media_class = "show"
                        else:
                            media_class = "movie"
                        item["media_class"] = media_class
                        xbmc.log(
                            "BDIX: media_class missing, inferred %s" % media_class,
                            xbmc.LOGWARNING,
                        )

                    if media_class != "movie":
                        continue

                    meta = update_movie_metadata(item, http_client, tmdb_client=tmdb_client)
                    if meta is None:
                        xbmc.log("BDIX: missing title, skipping item", xbmc.LOGWARNING)
                        continue

                    title = meta["title"]
                    year = meta["year"]
                    if year is None:
                        path_year = item.get("year") or _extract_path_year(item.get("path", ""))
                        if path_year is not None:
                            year = path_year
                            meta["year"] = year
                        else:
                            xbmc.log("BDIX: missing year, skipping item", xbmc.LOGWARNING)
                            continue

                    db = _get_movie_db(year)
                    _movie_existed = db.get_movie(tmdb_id=meta["tmdb_id"]) is not None

                    movie_row_id = db.upsert_movie(
                        tmdb_id=meta["tmdb_id"],
                        tvdb_id=None,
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
                        uniqueids=meta["uniqueids"],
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
            xbmc.log(f"BDIX service: scrape error for {server_url}: {exc}", xbmc.LOGERROR)

        # TV shows
        try:
            for plugin_class in registry.get_plugins():
                if abort and abort():
                    stats["errors"].append(f"{server_url}: aborted by user")
                    break
                if limit and stats["episodes_stored"] >= limit:
                    break
                plugin = plugin_class(http_client, server_url)
                if not plugin.can_handle(server_url):
                    continue
                for item in plugin.crawl_tv("", max_shows=0, max_seasons=0):
                    if abort and abort():
                        stats["errors"].append(f"{server_url}: aborted by user")
                        break
                    if limit and stats["episodes_stored"] >= limit:
                        break

                    if not item.get("url"):
                        xbmc.log("BDIX: missing url, skipping item", xbmc.LOGWARNING)
                        continue

                    media_class = item.get("media_class")
                    if not media_class:
                        if "season" in item or "episode" in item:
                            media_class = "show"
                        else:
                            media_class = "movie"
                        item["media_class"] = media_class
                        xbmc.log(
                            "BDIX: media_class missing, inferred %s" % media_class,
                            xbmc.LOGWARNING,
                        )

                    if media_class != "show":
                        continue

                    show_title = item.get("show_title", "")
                    if not show_title:
                        xbmc.log("BDIX: missing show_title, skipping item", xbmc.LOGWARNING)
                        continue

                    show_year = item.get("show_year")
                    if show_year is None:
                        show_year = _extract_path_year(item.get("path", ""))
                    season = item.get("season")
                    episode = item.get("episode")

                    show_meta = update_show_metadata(item, http_client)
                    if show_meta is None:
                        continue

                    real_tvdb_id = show_meta["tvdb_id"]
                    real_tmdb_id = show_meta["tmdb_id"]
                    show_details = show_meta["show_details"]

                    show_id = None
                    if real_tvdb_id is not None and show_details is not None:
                        if show_title in seen_shows:
                            cached = seen_shows[show_title]
                            show_id = cached.get("show_id")
                        else:
                            show_db = _get_show_db(show_year)
                            show_id = show_db.upsert_tvshow(
                                tmdb_id=real_tmdb_id,
                                tvdb_id=real_tvdb_id,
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
                                uniqueids=json.dumps(show_details.get("uniqueids", {}))
                                if show_details.get("uniqueids")
                                else None,
                                seasons_count=show_details.get("seasons_count"),
                            )
                            seen_shows[show_title] = {
                                "tvdb_id": real_tvdb_id,
                                "tmdb_id": real_tmdb_id,
                                "show_id": show_id,
                            }
                            stats["shows_found"] += 1

                    if show_id is None and real_tvdb_id is not None:
                        if show_title in seen_shows:
                            show_id = seen_shows[show_title].get("show_id")

                    if show_id is None:
                        xbmc.log("BDIX: show_id missing, skipping season/episode storage", xbmc.LOGWARNING)
                        continue

                    if season is None or episode is None:
                        xbmc.log("BDIX: season/episode missing, skipping episode storage", xbmc.LOGWARNING)
                        continue

                    show_db = _get_show_db(show_year)

                    season_key = (show_title, season)
                    if season_key not in seen_seasons:
                        seen_seasons.add(season_key)
                        stats["seasons_added"] += 1
                        show_db.upsert_season(
                            show_id=show_id,
                            season=season,
                            title=f"Season {season}",
                            poster_url=None,
                            plot=None,
                        )

                    ep_title = show_meta["ep_title"]
                    ep_plot = show_meta["ep_plot"]
                    ep_rating = show_meta["ep_rating"]
                    ep_vote_count = show_meta["ep_vote_count"]
                    ep_air_date = show_meta["ep_air_date"]
                    ep_poster_url = show_meta["ep_poster_url"]
                    ep_uniqueids = show_meta["ep_uniqueids"]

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
                        )
                        stats["episodes_stored"] += 1

                    if tv_progress_callback:
                        tv_progress_callback(
                            stats["servers_scraped"],
                            stats["shows_found"],
                            stats["seasons_added"],
                            stats["episodes_stored"],
                        )
        except (ValueError, OSError) as exc:
            msg = f"{server_url}: {exc}"
            stats["errors"].append(msg)
            xbmc.log(f"BDIX service: TV scrape error for {server_url}: {exc}", xbmc.LOGERROR)

        if movie_progress_callback:
            movie_progress_callback(
                stats["servers_scraped"],
                stats["videos_found"],
                stats["movies_stored"],
                stats["sources_added"],
            )

    _close_all()
    return stats

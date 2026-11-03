"""
Incremental scraping pipeline.

Broad-scan folders, only deep-scan changed ones. Compares against the
scanned_folders table (folder_path + file_count) and skips unchanged folders.
"""

import json
import sqlite3
import xbmc
from urllib.error import URLError
from urllib.parse import unquote, urlparse

from resources.lib.core.extract import _extract_path_year
from resources.lib.core.settings import pseudo_id
from resources.lib.metadata.unified import MetadataClient
from resources.lib.scrape.scraper import H5aiScraper, _parse_show_folder_name


def run_scrape_incremental(
    http_client,
    db_manager,
    movie_servers,
    tv_servers,
    matcher,
    limit=0,
    progress_callback=None,
    abort=None,
    tmdb_client=None,
):
    """
    Incremental scraping: broad-scan folders, only deep-scan changed ones.

    For each server:
        1. Broad scan: list immediate subfolders (year folders for movies,
           alpha/show folders for TV)
        2. Compare against scanned_folders table (folder_path + file_count)
        3. If folder is new or file_count changed -> deep-scan that folder
        4. If folder is unchanged -> skip entirely
        5. Update scanned_folders after each deep scan

    This avoids re-crawling thousands of unchanged files on every rescan.

    Args:
        http_client: object with .get(url) -> (ok, html, error)
        db_manager: DatabaseManager instance
        movie_servers: list of movie base URL strings
        tv_servers: list of TV base URL strings
        matcher: match_filename function for movies
        limit: max items per folder (0 = unlimited)
        progress_callback: optional callable(stats) called after each folder
        abort: optional callable() -> bool; if True, stops scanning
        tmdb_client: optional MetadataClient instance

    Returns:
        dict with stats: {servers_scraped, folders_checked, folders_scanned,
                          videos_found, movies_stored, sources_added,
                          shows_found, seasons_added, episodes_stored, errors}
    """
    stats = {
        "servers_scraped": 0,
        "folders_checked": 0,
        "folders_scanned": 0,
        "videos_found": 0,
        "movies_stored": 0,
        "sources_added": 0,
        "shows_found": 0,
        "seasons_added": 0,
        "episodes_stored": 0,
        "errors": [],
    }

    meta = tmdb_client or MetadataClient()
    seen_shows = {}
    db_manager._ensure_dirs()

    # Cache of open movie databases keyed by year
    movie_dbs = {}

    def _get_movie_db(year):
        if year not in movie_dbs:
            movie_dbs[year] = db_manager.get_movie_db(year)
        return movie_dbs[year]

    def _close_all_movie_dbs():
        for db in movie_dbs.values():
            try:
                db.close()
            except sqlite3.Error as exc:
                xbmc.log(f"BDIX: close movie db failed: {exc}", xbmc.LOGWARNING)
        movie_dbs.clear()

    # Cache of open show databases keyed by year
    show_dbs = {}

    def _get_show_db(year):
        if year not in show_dbs:
            show_dbs[year] = db_manager.get_show_db(year)
        return show_dbs[year]

    def _close_all_show_dbs():
        for db in show_dbs.values():
            try:
                db.close()
            except sqlite3.Error as exc:
                xbmc.log(f"BDIX: close show db failed: {exc}", xbmc.LOGWARNING)
        show_dbs.clear()

    def _should_rescan(folder_path, expected_count, server):
        existing = db_manager.get_scanned_folder(folder_path, server)
        if existing is None:
            return True
        return existing.get("file_count") != expected_count

    def _record_folder(folder_path, folder_type, file_count, server):
        db_manager.upsert_scanned_folder(
            folder_path, folder_type, file_count, server
        )

    for server_url in movie_servers:
        if not server_url:
            continue
        if abort and abort():
            break

        stats["servers_scraped"] += 1

        scraper = H5aiScraper(http_client, server_url)
        year_folders = list(scraper.broad_scan_folders(""))

        for yf in year_folders:
            if abort and abort():
                break

            folder_path = yf["rel_path"]
            year = yf.get("year")
            stats["folders_checked"] += 1

            if not _should_rescan(folder_path, yf.get("file_count", 0), server_url):
                continue

            items = list(scraper._crawl_year(yf["rel_path"], year, set()))

            stats["folders_scanned"] += 1
            stats["videos_found"] += len(items)

            for item in items:
                if limit and stats["movies_stored"] >= limit:
                    break

                parsed = urlparse(item["url"])
                filename = unquote(parsed.path.rsplit("/", 1)[-1])
                path_year = item.get("year") or _extract_path_year(item["path"])

                title, year, _conf = matcher(filename, path_year=path_year)
                if not title:
                    continue
                if not year and path_year:
                    year = path_year

                # Open the per-year movie database
                db = _get_movie_db(year)

                real_tmdb_id = None
                poster_url = ""
                backdrop_url = ""
                plot = ""
                tagline = ""
                rating = None
                vote_count = None
                genres = None
                studio = None
                country = None
                runtime = None
                premiered = None
                cast = None
                uniqueids = None

                try:
                    search = meta.search_movie(title, year=year)
                    if search:
                        real_tmdb_id = int(search["id"])
                        details = meta.get_movie_details(real_tmdb_id)
                        if details:
                            poster_url = details.get("poster_url", "") or ""
                            backdrop_url = details.get("backdrop_url", "") or ""
                            plot = details.get("plot", "") or ""
                            tagline = details.get("tagline", "") or ""
                            rating = details.get("rating")
                            vote_count = details.get("vote_count")
                            genres = ", ".join(details.get("genres", []))
                            studio = ", ".join(details.get("studio", []))
                            country = ", ".join(details.get("country", []))
                            runtime = details.get("runtime")
                            premiered = details.get("premiered")
                            cast = (
                                json.dumps(details.get("cast", []))
                                if details.get("cast")
                                else None
                            )
                            uniqueids = (
                                json.dumps(details.get("uniqueids", {}))
                                if details.get("uniqueids")
                                else None
                            )
                except (URLError, ValueError, OSError) as exc:
                    xbmc.log(
                        f"BDIX: metadata lookup failed for {title}: {exc}",
                        xbmc.LOGWARNING,
                    )

                poster = poster_url
                pseudo_tmdb = pseudo_id(item["url"])
                store_tmdb_id = real_tmdb_id if real_tmdb_id else pseudo_tmdb

                movie_id = db.upsert_movie(
                    tmdb_id=store_tmdb_id,
                    tvdb_id=None,
                    title=title,
                    original_title=None,
                    year=year,
                    poster=poster,
                    poster_url=poster_url,
                    backdrop_url=backdrop_url,
                    plot=plot,
                    tagline=tagline,
                    rating=rating,
                    vote_count=vote_count,
                    genres=genres,
                    studio=studio,
                    country=country,
                    runtime=runtime,
                    premiered=premiered,
                    cast=cast,
                    uniqueids=uniqueids,
                )
                stats["movies_stored"] += 1

                db.add_source(
                    movie_id=movie_id,
                    server=item["server"],
                    path=item["path"],
                    url=item["url"],
                    quality=item["quality"],
                )
                stats["sources_added"] += 1

            _record_folder(folder_path, "movie_year", len(items), server_url)

            if progress_callback:
                progress_callback(stats)

    for server_url in tv_servers:
        if not server_url:
            continue
        if abort and abort():
            break

        stats["servers_scraped"] += 1

        scraper = H5aiScraper(http_client, server_url)
        top_folders = list(scraper.broad_scan_folders(""))

        for tf in top_folders:
            if abort and abort():
                break

            folder_path = tf["rel_path"]
            stats["folders_checked"] += 1

            if not _should_rescan(folder_path, tf.get("file_count", 0), server_url):
                continue

            show_info = _parse_show_folder_name(tf["display_name"])
            if show_info:
                folder_episodes = 0
                for item in scraper._crawl_show_folder(
                    tf["rel_path"], show_info, set()
                ):
                    stats["folders_scanned"] += 1
                    stats["episodes_stored"] += 1
                    folder_episodes += 1

                    show_title = item.get("show_title", "")
                    show_year = item.get("show_year")
                    season = item.get("season")
                    episode = item.get("episode")
                    _ep_existed = False

                    # Log every single episode so the user can see scrape progress
                    xbmc.log(
                        "BDIX TV: episode {} stored: {} S{:02d}E{:02d}".format(
                            stats["episodes_stored"],
                            show_title,
                            season or 0,
                            episode or 0,
                        ),
                        xbmc.LOGINFO,
                    )
                    # Fire progress callback for every episode for live UI updates
                    if progress_callback:
                        progress_callback(
                            stats["servers_scraped"],
                            stats["shows_found"],
                            stats["seasons_added"],
                            stats["episodes_stored"],
                            show_title=show_title if not _ep_existed else None,
                            season=season if not _ep_existed else None,
                            episode=episode if not _ep_existed else None,
                        )

                    if not show_title:
                        continue

                    real_tvdb_id = None
                    real_tmdb_id = None
                    search_result = None
                    show_details = None

                    if show_title in seen_shows:
                        cached = seen_shows[show_title]
                        real_tvdb_id = cached.get("tvdb_id")
                        real_tmdb_id = cached.get("tmdb_id")
                        search_result = cached.get("search")
                        show_details = cached.get("details")
                    else:
                        try:
                            search_result = meta.search_tvshow(show_title, year=show_year)
                            if search_result:
                                real_tvdb_id = int(search_result["id"])
                                show_details = meta.get_tv_details(real_tvdb_id)
                                seen_shows[show_title] = {
                                    "tvdb_id": real_tvdb_id,
                                    "tmdb_id": search_result.get("tmdb_id"),
                                    "search": search_result,
                                    "details": show_details,
                                }
                                stats["shows_found"] += 1
                        except (URLError, ValueError, OSError) as exc:
                            xbmc.log(
                                f"BDIX: TV lookup failed for {show_title}: {exc}",
                                xbmc.LOGWARNING,
                            )

                    show_id = None
                    if real_tvdb_id is not None and show_details is not None:
                        show_db = _get_show_db(show_year)
                        show_id = show_db.upsert_tvshow(
                            tmdb_id=search_result.get("tmdb_id") if search_result else None,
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
                            collection=json.dumps(
                                show_details.get("collection", {})
                            )
                            if show_details.get("collection")
                            else None,
                            cast=json.dumps(show_details.get("cast", []))
                            if show_details.get("cast")
                            else None,
                            uniqueids=json.dumps(
                                show_details.get("uniqueids", {})
                            )
                            if show_details.get("uniqueids")
                            else None,
                            seasons_count=show_details.get("seasons_count"),
                        )

                    if show_id is not None and season is not None:
                        show_db = _get_show_db(show_year)
                        show_db.upsert_season(
                            show_id=show_id,
                            season=season,
                            title=f"Season {season}",
                            poster_url=None,
                            plot=None,
                        )
                        stats["seasons_added"] += 1

                    ep_poster_url = ""
                    ep_plot = ""
                    ep_rating = None
                    ep_vote_count = None
                    ep_air_date = None
                    ep_uniqueids = None

                    if show_id is not None and season is not None and episode is not None:
                        try:
                            ep_details = meta.get_episode_details(
                                real_tvdb_id, season, episode
                            )
                            if ep_details:
                                ep_poster_url = ep_details.get("poster_url", "") or ""
                                (
                                    ep_details.get("backdrop_url", "") or ""
                                )
                                ep_plot = ep_details.get("plot", "") or ""
                                ep_rating = ep_details.get("rating")
                                ep_vote_count = ep_details.get("vote_count")
                                ep_air_date = ep_details.get("air_date")
                                ep_uniqueids = (
                                    json.dumps(ep_details.get("uniqueids", {}))
                                    if ep_details.get("uniqueids")
                                    else None
                                )
                        except (URLError, ValueError, OSError) as exc:
                            xbmc.log(
                                f"BDIX: episode lookup failed for {show_title} S{season:02d}E{episode:02d}: {exc}",
                                xbmc.LOGWARNING,
                            )

                        show_db = _get_show_db(show_year)
                        show_db.upsert_episode(
                            show_id=show_id,
                            season=season,
                            episode=episode,
                            title="",
                            plot=ep_plot,
                            rating=ep_rating,
                            vote_count=ep_vote_count,
                            air_date=ep_air_date,
                            poster_url=ep_poster_url,
                            backdrop_url="",
                            url=item["url"],
                            quality=item["quality"],
                            uniqueids=ep_uniqueids,
                        )

                _record_folder(
                    folder_path,
                    "tv_show",
                    folder_episodes,
                    server_url,
                )
            else:
                # Alpha folder: count folders scanned but do not store items
                # (items are stored via the show-folder path below)
                for _ in scraper._crawl_alpha_folder(tf["rel_path"], set()):
                    stats["folders_scanned"] += 1

                _record_folder(folder_path, "tv_alpha", 0, server_url)

            if progress_callback:
                progress_callback(stats)

    _close_all_movie_dbs()
    _close_all_show_dbs()

    if progress_callback:
        progress_callback(stats)

    return stats

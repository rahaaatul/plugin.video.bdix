"""
TV scraping pipeline.

Orchestrates scraping all configured TV servers, sequentially, one episode
at a time: TVDB/TMDB lookup → store show → store season → store episode.
"""

import json
import sqlite3
import xbmc
from urllib.error import URLError

from resources.lib.metadata.unified import MetadataClient
from resources.lib.scrape.scraper import H5aiScraper


def run_scrape_tv(
    http_client,
    db_manager,
    servers,
    matcher,
    limit=0,
    max_shows=0,
    max_seasons=0,
    progress_callback=None,
    abort=None,
    tmdb_client=None,
) -> dict[str, int | list[str]]:
    """
    Orchestrate scraping all configured TV servers, sequentially.

    Pipeline per server:
        1. List alphabetical folders (0-9, A-L, M-R, S-Z)
        2. For each alpha folder: crawl show folders
        3. For each show folder: crawl seasons
        4. For each season: crawl episodes
        5. For each episode: match show name → TVDB/TMDB lookup → store show/season/episode

    Args:
        http_client: object with .get(url) -> (ok, html, error)
        db_manager: DatabaseManager instance
        servers: list of base URL strings (TV server base URLs)
        matcher: match_filename function (unused for TV, kept for API compatibility)
        limit: max episodes per server (0 = unlimited)
        max_shows: max number of shows to crawl per server (0 = unlimited)
        max_seasons: max number of seasons per show to crawl (0 = unlimited)
        progress_callback: optional callable(servers_scraped, shows_found,
            seasons_added, episodes_stored) called after each server
        abort: optional callable() -> bool; if True, stops scraping early
        tmdb_client: optional MetadataClient instance for metadata lookups

    Returns:
        dict with stats: {servers_scraped, shows_found, seasons_added,
                          episodes_stored, errors}
    """

    stats = {
        "servers_scraped": 0,
        "shows_found": 0,
        "seasons_added": 0,
        "episodes_stored": 0,
        "errors": [],
    }

    meta = tmdb_client or MetadataClient()
    db_manager._ensure_dirs()

    # Cache of open show databases keyed by year
    show_dbs = {}

    def _get_show_db(year):
        if year not in show_dbs:
            show_dbs[year] = db_manager.get_show_db(year)
        return show_dbs[year]

    def _close_all_dbs():
        for db in show_dbs.values():
            try:
                db.close()
            except sqlite3.Error as exc:
                xbmc.log(f"BDIX: close show db failed: {exc}", xbmc.LOGWARNING)
        show_dbs.clear()

    # Track shows we've already looked up this run (avoid duplicate lookups)
    seen_shows = {}
    # Track seasons we've already added this run (avoid duplicate season counts)
    seen_seasons = set()

    for server_url in servers:
        if not server_url:
            continue

        if abort and abort():
            stats["errors"].append(f"{server_url}: aborted by user")
            break

        try:
            scraper = H5aiScraper(http_client, server_url)
            stats["servers_scraped"] += 1

            # scraper.scrape_tv() is a generator — process each episode
            # one at a time: lookup → store show → store season → store episode
            for item in scraper.scrape_tv("", max_shows=max_shows, max_seasons=max_seasons):
                if abort and abort():
                    stats["errors"].append(f"{server_url}: aborted by user")
                    break

                if limit and stats["episodes_stored"] >= limit:
                    break

                stats["episodes_stored"] += 1

                show_title = item.get("show_title", "")
                show_year = item.get("show_year")
                season = item.get("season")
                episode = item.get("episode")

                if not show_title:
                    continue

                # --- TV show lookup (cached per show within this run) ---
                real_tvdb_id = None
                show_details = None
                show_id = None

                if show_title in seen_shows:
                    cached = seen_shows[show_title]
                    real_tvdb_id = cached.get("tvdb_id")
                    show_details = cached.get("details")
                else:
                    try:
                        search = meta.search_tvshow(show_title, year=show_year)
                        if search:
                            real_tvdb_id = int(search["id"])
                            show_details = meta.get_tv_details(real_tvdb_id)
                            seen_shows[show_title] = {
                                "tvdb_id": real_tvdb_id,
                                "tmdb_id": search.get("tmdb_id"),
                                "details": show_details,
                            }
                            stats["shows_found"] += 1

                            if show_details:
                                # Open the per-year show database
                                show_db = _get_show_db(show_year)
                                show_id = show_db.upsert_tvshow(
                                    tmdb_id=search.get("tmdb_id"),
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
                    except (URLError, ValueError, OSError) as exc:  # pragma: no cover - defensive
                        xbmc.log(
                            f"BDIX: TV lookup failed for {show_title}: {exc}",
                            xbmc.LOGWARNING,
                        )

                # Store season if we have a show id
                if show_id is not None and season is not None:
                    season_key = (show_title, season)
                    if season_key not in seen_seasons:
                        seen_seasons.add(season_key)
                        stats["seasons_added"] += 1
                    show_db = _get_show_db(show_year)
                    show_db.upsert_season(
                        show_id=show_id,
                        season=season,
                        title=f"Season {season}",
                        poster_url=None,
                        plot=None,
                    )

                # --- TV episode lookup ---
                ep_poster_url = ""
                ep_backdrop_url = ""
                ep_plot = ""
                ep_title = ""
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
                            ep_backdrop_url = ep_details.get("backdrop_url", "") or ""
                            ep_plot = ep_details.get("plot", "") or ""
                            ep_title = ep_details.get("title", "") or ""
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

                # Store episode
                show_db = _get_show_db(show_year)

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
                    backdrop_url=ep_backdrop_url,
                    url=item["url"],
                    quality=item["quality"],
                    uniqueids=ep_uniqueids,
                )

        except (URLError, ValueError, OSError) as exc:  # pragma: no cover - defensive
            msg = f"{server_url}: {exc}"
            stats["errors"].append(msg)
            xbmc.log(
                f"BDIX service: TV scrape error for {server_url}: {exc}",
                xbmc.LOGERROR,
            )

        if progress_callback:
            progress_callback(
                stats["servers_scraped"],
                stats["shows_found"],
                stats["seasons_added"],
                stats["episodes_stored"],
            )

    _close_all_dbs()
    return stats

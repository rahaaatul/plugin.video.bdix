"""
Movie scraping pipeline.

Orchestrates scraping all configured movie servers, sequentially, one video
at a time: match filename → TMDb lookup → store → next.
"""

import json
import sqlite3
import xbmc
from urllib.error import URLError
from urllib.parse import unquote, urlparse

from resources.lib.core.extract import _extract_path_year
from resources.lib.core.settings import pseudo_id
from resources.lib.metadata.tmdb import TMDBClient
from resources.lib.scrape.scraper import H5aiScraper


def run_scrape(
    http_client,
    db_manager,
    servers,
    matcher,
    limit=0,
    progress_callback=None,
    abort=None,
    tmdb_client=None,
) -> dict[str, int | list[str]]:
    """
    Orchestrate scraping all configured servers, sequentially.

    Pipeline per server:
        1. List year folders, sort latest-first
        2. For each year folder: crawl videos
        3. For each video: match filename → TMDb lookup → store → next

    Args:
        http_client: object with .get(url) -> (ok, html, error)
        db_manager: DatabaseManager instance
        servers: list of base URL strings
        matcher: match_filename function (filename, path_year=None) -> (title, year, conf)
        limit: max videos per server (0 = unlimited)
        progress_callback: optional callable(servers_scraped, videos_found,
            movies_stored, sources_added) called after each server
        abort: optional callable() -> bool; if True, stops scraping early
        tmdb_client: optional TMDbClient instance for metadata lookups

    Returns:
        dict with stats: {servers_scraped, videos_found, movies_stored, sources_added, errors}
    """
    stats = {
        "servers_scraped": 0,
        "videos_found": 0,
        "movies_stored": 0,
        "sources_added": 0,
        "errors": [],
    }

    xbmc.log(f"BDIX: run_scrape() entered, {len(servers)} servers", xbmc.LOGINFO)

    tmdb = tmdb_client or TMDBClient()
    xbmc.log("BDIX: run_scrape() TMDBClient ready", xbmc.LOGINFO)

    db_manager._ensure_dirs()
    xbmc.log("BDIX: run_scrape() dirs ensured, entering server loop", xbmc.LOGINFO)

    # Cache of open movie databases keyed by year
    movie_dbs = {}

    # In-run TMDB cache: (title, year) -> details dict, avoids repeated lookups

    def _get_movie_db(year):
        if year not in movie_dbs:
            movie_dbs[year] = db_manager.get_movie_db(year)
        return movie_dbs[year]

    def _close_all_dbs():
        for db in movie_dbs.values():
            try:
                db.close()
            except sqlite3.Error as exc:
                xbmc.log(f"BDIX: close movie db failed: {exc}", xbmc.LOGWARNING)
        movie_dbs.clear()

    for server_url in servers:
        if not server_url:
            continue

        if abort and abort():
            stats["errors"].append(f"{server_url}: aborted by user")
            break

        xbmc.log(
            "BDIX: scraping server {} ({}/{})".format(
                server_url, stats["servers_scraped"] + 1, len(servers)
            ),
            xbmc.LOGINFO,
        )

        try:
            scraper = H5aiScraper(http_client, server_url)
            stats["servers_scraped"] += 1

            # scraper.scrape() is now a generator — process each video
            # one at a time: match → TMDb lookup → store → next
            for item in scraper.scrape(""):
                if abort and abort():
                    stats["errors"].append(f"{server_url}: aborted by user")
                    break

                if limit and stats["movies_stored"] >= limit:
                    break

                stats["videos_found"] += 1

                # Extract filename from URL
                parsed = urlparse(item["url"])
                filename = unquote(parsed.path.rsplit("/", 1)[-1])

                # Year from the folder path (scraper already tags item with year)
                path_year = item.get("year") or _extract_path_year(item["path"])

                title, year, _conf = matcher(filename, path_year=path_year)

                if not title:
                    continue

                # Use folder year if matcher didn't find one
                if not year and path_year:
                    year = path_year

                # Skip items with no determinable year — we can't pick a DB file
                if year is None:
                    continue

                # Open the per-year movie database
                db = _get_movie_db(year)

                # --- TMDb metadata lookup ---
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
                mpaa = None
                trailer = None
                artwork = None
                collection = None

                try:
                    search = tmdb.search_movie(title, year=year)
                    if search:
                        real_tmdb_id = int(search["id"])
                        details = tmdb.get_movie_details(real_tmdb_id)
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
                            mpaa = details.get("mpaa") or ""
                            trailer = details.get("trailer") or ""
                            artwork = (
                                json.dumps(details.get("artwork", {}))
                                if details.get("artwork")
                                else None
                            )
                            collection = (
                                json.dumps(details.get("collection", {}))
                                if details.get("collection")
                                else None
                            )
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
                        f"BDIX: TMDb lookup failed for {title}: {exc}",
                        xbmc.LOGWARNING,
                    )

                # Poster from TMDb, fall back to empty (no local poster)

                # Store in database: use real TMDB id as PK when available,
                # otherwise fall back to URL-hash pseudo id for unmatched items.
                pseudo_tmdb = pseudo_id(item["url"])
                store_tmdb_id = real_tmdb_id if real_tmdb_id else pseudo_tmdb

                # Check if movie already exists (to avoid duplicate notifications)
                _movie_existed = db.get_movie(tmdb_id=store_tmdb_id) is not None

                movie_row_id = db.upsert_movie(
                    tmdb_id=store_tmdb_id,
                    tvdb_id=None,
                    title=title,
                    original_title=None,
                    year=year,
                    poster=poster_url,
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
                    mpaa=mpaa,
                    trailer=trailer,
                    artwork=artwork,
                    collection=collection,
                    cast=cast,
                    uniqueids=uniqueids,
                )
                stats["movies_stored"] += 1

                db.add_source(
                    movie_id=movie_row_id,
                    server=item["server"],
                    path=item["path"],
                    url=item["url"],
                    quality=item["quality"],
                )
                stats["sources_added"] += 1

                # Log every single movie so the user can see scrape progress
                xbmc.log(
                    "BDIX: [{}] movie {} stored: {} ({}) - {}".format(
                        server_url.rsplit("/", 2)[-2],
                        stats["movies_stored"],
                        title,
                        year,
                        item.get("quality", "?"),
                    ),
                    xbmc.LOGINFO,
                )
                # Fire progress callback for every movie for live UI updates.
                # Only pass title/year for NEW movies so the notification
                # shows "Added ..." only when a movie is first inserted.
                if progress_callback:
                    progress_callback(
                        stats["servers_scraped"],
                        stats["videos_found"],
                        stats["movies_stored"],
                        stats["sources_added"],
                        title=title if not _movie_existed else None,
                        year=year if not _movie_existed else None,
                    )

        except (URLError, ValueError, OSError) as exc:  # pragma: no cover - defensive
            msg = f"{server_url}: {exc}"
            stats["errors"].append(msg)
            xbmc.log(
                f"BDIX service: scrape error for {server_url}: {exc}",
                xbmc.LOGERROR,
            )

        if progress_callback:
            progress_callback(
                stats["servers_scraped"],
                stats["videos_found"],
                stats["movies_stored"],
                stats["sources_added"],
            )

    _close_all_dbs()
    return stats

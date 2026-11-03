"""
Parallel scraping execution.

Runs movie and TV scraping pipelines in concurrent threads.
"""

import threading
import xbmc
from urllib.error import URLError

from resources.lib.scrape.movie_pipeline import run_scrape
from resources.lib.scrape.tv_pipeline import run_scrape_tv


def run_scrape_all(
    http_client,
    db_manager,
    movie_servers,
    tv_servers,
    matcher,
    limit=0,
    progress_callback=None,
    abort=None,
    tmdb_client=None,
    movie_progress_callback=None,
    tv_progress_callback=None,
) -> dict[str, dict[str, int | list[str]]]:
    """
    Run movie and TV scraping pipelines in parallel threads.

    Each pipeline processes items sequentially (one-by-one) within itself,
    but the two pipelines run concurrently so both servers are being crawled
    at the same time.

    Args:
        http_client: object with .get(url) -> (ok, html, error)
        db_manager: DatabaseManager instance
        movie_servers: list of movie base URL strings
        tv_servers: list of TV base URL strings
        matcher: match_filename function for movies
        limit: max items per server (0 = unlimited) — applies to each pipeline
        progress_callback: optional callable(movie_stats, tv_stats) called after
            each pipeline completes
        abort: optional callable() -> bool; if True, both pipelines stop
        tmdb_client: optional TMDbClient instance (shared between pipelines)
        movie_progress_callback: optional callable(servers_scraped, videos_found,
            movies_stored, sources_added) called after each movie server
        tv_progress_callback: optional callable(servers_scraped, shows_found,
            seasons_added, episodes_stored) called after each TV server

    Returns:
        dict with stats: {movie_stats, tv_stats}
    """
    results = {}

    def movie_thread():
        try:
            results["movie_stats"] = run_scrape(
                http_client=http_client,
                db_manager=db_manager,
                servers=movie_servers,
                matcher=matcher,
                limit=limit,
                progress_callback=movie_progress_callback,
                abort=abort,
                tmdb_client=tmdb_client,
            )
        except (URLError, ValueError, OSError) as exc:  # pragma: no cover - defensive
            xbmc.log(
                f"BDIX: movie scrape thread error: {exc}",
                xbmc.LOGERROR,
            )
            results["movie_stats"] = {
                "servers_scraped": 0,
                "videos_found": 0,
                "movies_stored": 0,
                "sources_added": 0,
                "errors": [str(exc)],
            }

    def tv_thread():
        try:
            results["tv_stats"] = run_scrape_tv(
                http_client=http_client,
                db_manager=db_manager,
                servers=tv_servers,
                matcher=None,
                limit=limit,
                progress_callback=tv_progress_callback,
                abort=abort,
                tmdb_client=tmdb_client,
            )
        except (URLError, ValueError, OSError) as exc:  # pragma: no cover - defensive
            xbmc.log(
                f"BDIX: TV scrape thread error: {exc}",
                xbmc.LOGERROR,
            )
            results["tv_stats"] = {
                "servers_scraped": 0,
                "shows_found": 0,
                "seasons_added": 0,
                "episodes_stored": 0,
                "errors": [str(exc)],
            }

    thread_movie = threading.Thread(target=movie_thread, daemon=True)
    thread_tv = threading.Thread(target=tv_thread, daemon=True)

    thread_movie.start()
    thread_tv.start()

    thread_movie.join()
    thread_tv.join()

    movie_stats = results.get(
        "movie_stats",
        {
            "servers_scraped": 0,
            "videos_found": 0,
            "movies_stored": 0,
            "sources_added": 0,
            "errors": [],
        },
    )
    tv_stats = results.get(
        "tv_stats",
        {
            "servers_scraped": 0,
            "shows_found": 0,
            "seasons_added": 0,
            "episodes_stored": 0,
            "errors": [],
        },
    )

    if progress_callback:
        progress_callback(movie_stats, tv_stats)

    return {
        "movie_stats": movie_stats,
        "tv_stats": tv_stats,
    }

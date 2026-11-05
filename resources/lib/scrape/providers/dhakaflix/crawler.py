"""
BDIX h5ai crawler — shared crawl logic for DhakaFlix provider plugins.

Parses h5ai v0.29.0 fallback HTML tables using Python's built-in HTMLParser.
Each row has an <img alt="folder|file"> in the first cell and an
<a href> in the second cell.
"""

try:
    import requests
except ImportError:  # pragma: no cover - Kodi provides script.module.requests
    requests = None

if requests is not None:
    _CRAWL_EXCEPTIONS = (requests.RequestException, ConnectionError, OSError)
else:
    _CRAWL_EXCEPTIONS = (ConnectionError, OSError)

try:
    import xbmc
except ImportError:  # pragma: no cover - only outside Kodi
    xbmc = None

from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlparse

from resources.lib.core.telemetry import log_exception
from resources.lib.scrape.providers.base import (
    BaseScraperPlugin,
    _extract_season_number,
    _extract_year_from_folder,
    _is_folder,
    _is_video,
    _parse_episode_filename,
    _parse_show_folder_name,
    _parse_show_folder_name_loose,
    _quality_from_path,
)


class _H5AiRowParser(HTMLParser):
    """Extracts (href, text, img_alt) from h5ai fallback table rows."""

    def __init__(self):
        super().__init__()
        self.links = []  # list of (href, text, img_alt)
        self._in_row = False
        self._in_anchor = False
        self._in_img = False
        self._current_href = ""
        self._current_text = []
        self._current_img_alt = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "tr":
            self._in_row = True
            self._current_href = ""
            self._current_text = []
            self._current_img_alt = ""
        elif tag == "a" and self._in_row:
            self._in_anchor = True
            self._current_href = attrs.get("href", "") or ""
        elif tag == "img" and self._in_row:
            self._in_img = True
            self._current_img_alt = attrs.get("alt", "") or ""

    def handle_endtag(self, tag):
        if tag == "tr":
            self._in_row = False
        elif tag == "a" and self._in_anchor:
            text = "".join(self._current_text).strip()
            self.links.append((self._current_href, text, self._current_img_alt))
            self._in_anchor = False
        elif tag == "img":
            self._in_img = False

    def handle_data(self, data):
        if self._in_anchor:
            self._current_text.append(data)


def _iter_links(html, base_url, scraper_base_url=None):
    """Parse h5ai fallback table rows and yield link records.

    Args:
        html: HTML content to parse
        base_url: URL of the page being parsed (used to resolve relative hrefs)
        scraper_base_url: Base URL of the scraper (used to compute rel_path).
                          If not provided, rel_path is relative to base_url.

    Yields:
        dict with keys: href, text, img_alt, is_folder, absolute_url,
        rel_path, display_name
    """

    parser = _H5AiRowParser()
    try:
        parser.feed(html)
    except (ValueError, TypeError):
        return

    rel_base = scraper_base_url or base_url

    for href, text, img_alt in parser.links:
        if not href or href.startswith("?"):
            continue
        if href == ".." or text.strip().lower() == "parent directory":
            continue

        is_folder = _is_folder(href, img_alt)
        display_name = unquote(href.rstrip("/"))
        absolute_url = urljoin(base_url, href)
        absolute_url = absolute_url.split("?")[0].split("#")[0]
        rel_path = absolute_url.replace(rel_base, "", 1)

        yield {
            "href": href,
            "text": text,
            "img_alt": img_alt,
            "is_folder": is_folder,
            "absolute_url": absolute_url,
            "rel_path": rel_path,
            "display_name": display_name,
        }


class H5aiCrawler(BaseScraperPlugin):
    """Crawls an h5ai directory listing year-by-year, latest first.

    Yields video item dicts one at a time.
    """

    name = "h5ai"

    def _safe_get(self, url):
        try:
            return self.http.get(url)
        except _CRAWL_EXCEPTIONS as exc:
            log_exception("crawler._safe_get", exc, level=xbmc.LOGWARNING)
            return False, "", str(exc)

    def can_handle(self, url: str) -> bool:
        """H5ai plugin handles any h5ai server URL."""
        return True

    def crawl_flat_movies(self, start_url, visited=None):
        """Recursively crawl a flat movie layout, yielding video item dicts.

        Used by providers whose content is organised as arbitrary nesting of
        folders ending in per-movie folders containing video files.
        """
        if visited is None:
            visited = set()
        if start_url in visited:
            return
        visited.add(start_url)

        ok, html, _error = self._safe_get(start_url)
        if not ok:
            return

        links = list(_iter_links(html, start_url, self.base_url))
        folders = [link for link in links if link["is_folder"]]
        direct_videos = [
            link for link in links
            if not link["is_folder"] and _is_video(link["display_name"])
        ]

        if direct_videos:
            last_seg = unquote(start_url.rstrip("/").rsplit("/", 1)[-1])
            folder_year = _extract_year_from_folder(last_seg)
            for link in links:
                if link["is_folder"] or not _is_video(link["display_name"]):
                    continue
                absolute_url = self._normalise(link["absolute_url"])
                rel = absolute_url.replace(self.base_url, "", 1)
                year = folder_year
                if year is None:
                    year = _extract_year_from_folder(link["display_name"])
                yield {
                    "type": "video",
                    "url": absolute_url,
                    "quality": _quality_from_path(absolute_url),
                    "server": urlparse(absolute_url).netloc,
                    "path": rel,
                    "year": year,
                }
            return

        for folder in folders:
            child_url = self._normalise(folder["absolute_url"])
            yield from self.crawl_flat_movies(child_url, visited)

    # ------------------------------------------------------------------
    # Movies
    # ------------------------------------------------------------------

    def crawl_movies(self, path=""):
        """
        Crawl from base_url + path and yield video item dicts,
        grouped by year folder, years sorted latest-first.

        Each dict: {type, url, quality, server, path, year}
        """
        visited = set()

        yield from self._crawl_year_from_base(path, visited)

    def _crawl_year_from_base(self, path, visited):
        """List the base URL to find year folders like '(2026)/'."""
        url = self.base_url + path
        if url in visited:
            return
        visited.add(url)

        ok, html, _error = self._safe_get(url)
        if not ok:
            return

        year_folders = []
        for link in _iter_links(html, url, self.base_url):
            year = _extract_year_from_folder(link["display_name"])
            if year is None:
                continue

            absolute_url = self._normalise(link["absolute_url"])
            rel = absolute_url.replace(self.base_url, "", 1)

            year_folders.append(
                {
                    "year": year,
                    "rel_path": rel,
                    "display_name": link["display_name"],
                }
            )

        # Sort years descending (latest first)
        year_folders.sort(key=lambda yf: yf["year"], reverse=True)

        for yf in year_folders:
            year = yf["year"]
            year_rel = yf["rel_path"]
            yield from self._crawl_year(year_rel, year, visited)

    def _crawl_year(self, year_rel_path, year, visited):
        """Crawl all videos inside a year folder, recursing into subfolders."""
        url = self.base_url + year_rel_path
        if url in visited:
            return
        visited.add(url)

        ok, html, _error = self._safe_get(url)
        if not ok:
            return

        for link in _iter_links(html, url, self.base_url):
            display_name = link["display_name"]
            if not display_name or display_name in ("/", ""):
                continue

            absolute_url = self._normalise(link["absolute_url"])
            rel = absolute_url.replace(self.base_url, "", 1)

            if link["is_folder"]:
                yield from self._crawl_year(rel, year, visited)
            elif _is_video(display_name):
                yield {
                    "type": "video",
                    "url": absolute_url,
                    "quality": _quality_from_path(absolute_url),
                    "server": urlparse(absolute_url).netloc,
                    "path": rel,
                    "year": year,
                }

    # ------------------------------------------------------------------
    # TV Shows
    # ------------------------------------------------------------------

    def crawl_tv(self, path="", max_shows=0, max_seasons=0):
        """
        Crawl an h5ai TV directory, yielding episode items one at a time.

        Supports two folder layouts:
          Layout A (alpha-indexed, e.g. TV-WEB-Series/):
              base/ → alphabetical folders → show folders → seasons → episodes
          Layout B (direct shows, e.g. Korean TV & WEB Series/):
              base/ → show folders → seasons → episodes

        Auto-detects the layout by checking if the base contains show folders
        matching '(TV Series YYYY)' / '(TV Mini Series YYYY)' directly.

        Args:
            path: relative path to crawl from base_url
            max_shows: max number of shows to crawl (0 = unlimited)
            max_seasons: max number of seasons per show to crawl (0 = unlimited)

        Each yielded dict: {type, url, quality, server, path, year,
                            show_title, show_year, season, episode}
        """
        visited = set()
        base_url = self.base_url + path
        state = {"shows_crawled": 0}

        # Step 1: List the base URL
        ok, html, _error = self._safe_get(base_url)
        if not ok:
            return
        visited.add(self._normalise(base_url))

        # Step 2: Check if base contains show folders directly (Layout B)
        # or alphabetical folders (Layout A)
        show_folders = []
        alpha_folders = []

        for link in _iter_links(html, base_url, self.base_url):
            display_name = link["display_name"]
            rel = link["rel_path"]

            show_info = _parse_show_folder_name(display_name)
            if show_info is not None:
                # Layout B: show folder directly at base
                show_folders.append(
                    {
                        "rel_path": rel,
                        "display_name": display_name,
                        "show_info": show_info,
                    }
                )
            else:
                # Could be an alpha folder (Layout A) or something else
                alpha_folders.append(
                    {
                        "sort_key": self._alpha_sort_key(display_name),
                        "rel_path": rel,
                        "display_name": display_name,
                    }
                )

        if show_folders:
            # Layout B: crawl show folders directly
            for sf in show_folders:
                if max_shows and state["shows_crawled"] >= max_shows:
                    break
                state["shows_crawled"] += 1
                for item in self._crawl_show_folder(
                    sf["rel_path"], sf["show_info"], visited, max_seasons, state
                ):
                    yield item
        elif alpha_folders:
            # Layout A: sort and crawl alpha folders
            alpha_folders.sort(key=lambda af: af["sort_key"])
            for af in alpha_folders:
                for item in self._crawl_alpha_folder(
                    af["rel_path"], visited, max_shows, max_seasons, state
                ):
                    yield item
        else:
            # Layout C fallback: treat all folders as show folders
            # (e.g. WWE/AEW with year folders, Awards with # folders)
            all_folders = []
            for link in _iter_links(html, base_url, self.base_url):
                all_folders.append(
                    {
                        "rel_path": link["rel_path"],
                        "display_name": link["display_name"],
                    }
                )

            for af in all_folders:
                if max_shows and state["shows_crawled"] >= max_shows:
                    break
                # Try to parse as show folder; if not, use display name as title
                show_info = _parse_show_folder_name(af["display_name"])
                if show_info is None:
                    show_info = {"title": af["display_name"], "year": None}
                state["shows_crawled"] += 1
                for item in self._crawl_show_folder(
                    af["rel_path"], show_info, visited, max_seasons, state
                ):
                    yield item

    @staticmethod
    def _alpha_sort_key(display_name):
        """Sort key for alphabetical folders: 0-9 first, then A-Z."""
        name = display_name.strip()
        if name and name[0].isdigit():
            return (0, name)
        if name:
            return (1, name.upper())
        return (2, name)

    def _crawl_alpha_folder(self, alpha_rel_path, visited, max_shows=0, max_seasons=0, state=None):
        """Crawl an alphabetical folder for show folders."""
        if state is None:
            state = {"shows_crawled": 0}
        url = self.base_url + alpha_rel_path
        if url in visited:
            return
        visited.add(url)

        ok, html, _error = self._safe_get(url)
        if not ok:
            return

        for link in _iter_links(html, url, self.base_url):
            if max_shows and state["shows_crawled"] >= max_shows:
                break
            display_name = link["display_name"]
            show_info = _parse_show_folder_name(display_name)
            if show_info is None:
                # Try loose match (awards, concerts, etc.)
                show_info = _parse_show_folder_name_loose(display_name)
            if show_info is None:
                continue

            state["shows_crawled"] += 1
            yield from self._crawl_show_folder(
                link["rel_path"], show_info, visited, max_seasons, state
            )

    def _crawl_show_folder(self, show_rel_path, show_info, visited, max_seasons=0, state=None):
        """Crawl a show folder for seasons."""
        if state is None:
            state = {"shows_crawled": 0}
        url = self.base_url + show_rel_path
        if url in visited:
            return
        visited.add(url)

        ok, html, _error = self._safe_get(url)
        if not ok:
            return

        seasons = []
        for link in _iter_links(html, url, self.base_url):
            display_name = link["display_name"]
            season_num = _extract_season_number(display_name)
            if season_num is None:
                continue

            seasons.append(
                {
                    "season": season_num,
                    "rel_path": link["rel_path"],
                    "display_name": display_name,
                }
            )

        # Sort seasons ascending
        seasons.sort(key=lambda s: s["season"])

        seasons_crawled = 0
        for season_info in seasons:
            if max_seasons and seasons_crawled >= max_seasons:
                break
            seasons_crawled += 1
            yield from self._crawl_season_folder(
                season_info["rel_path"], show_info, season_info["season"], visited
            )

        # If no seasons found, crawl video files directly from the show folder
        # (e.g. awards: 70th Filmfare Awards (2025)/70th Filmfare Awards...mkv)
        if not seasons:
            yield from self._crawl_videos_in_show_folder(
                url, show_info
            )

    def _crawl_videos_in_show_folder(self, show_url, show_info):
        """Crawl video files directly inside a show folder (no Season subfolders).

        Used for awards, concerts, and specials where the year IS the season
        and video files sit directly in the show folder."""
        ok, html, _error = self._safe_get(show_url)
        if not ok:
            return

        season = show_info.get("year") or 1
        episode_counter = 0

        for link in _iter_links(html, show_url, self.base_url):
            display_name = link["display_name"]
            if not display_name or display_name in ("/", ""):
                continue

            absolute_url = self._normalise(link["absolute_url"])
            rel = absolute_url.replace(self.base_url, "", 1)

            if link["is_folder"]:
                continue
            elif _is_video(display_name):
                episode_counter += 1
                # Try SxxExx from filename; fall back to sequential episode
                ep_info = _parse_episode_filename(display_name)
                episode = ep_info["episode"] if ep_info else episode_counter
                yield {
                    "type": "episode",
                    "url": absolute_url,
                    "quality": _quality_from_path(absolute_url),
                    "server": urlparse(absolute_url).netloc,
                    "path": rel,
                    "show_title": show_info["title"],
                    "show_year": show_info["year"],
                    "season": season,
                    "episode": episode,
                }

    def _crawl_season_folder(self, season_rel_path, show_info, season_num, visited):
        """Crawl a season folder for episode files.
        Yields episode item dicts."""
        url = self.base_url + season_rel_path
        if url in visited:
            return
        visited.add(url)

        ok, html, _error = self._safe_get(url)
        if not ok:
            return

        for link in _iter_links(html, url, self.base_url):
            display_name = link["display_name"]
            if not display_name or display_name in ("/", ""):
                continue

            absolute_url = self._normalise(link["absolute_url"])
            rel = absolute_url.replace(self.base_url, "", 1)

            if link["is_folder"]:
                # Skip subfolders inside a season
                continue
            elif _is_video(display_name):
                ep_info = _parse_episode_filename(display_name)
                if ep_info is None:
                    continue
                yield {
                    "type": "episode",
                    "url": absolute_url,
                    "quality": _quality_from_path(absolute_url),
                    "server": urlparse(absolute_url).netloc,
                    "path": rel,
                    "show_title": show_info["title"],
                    "show_year": show_info["year"],
                    "season": season_num,
                    "episode": ep_info["episode"],
                }

    # ------------------------------------------------------------------
    # Broad scan (folder listing only, no deep crawl)
    # ------------------------------------------------------------------

    def crawl(self, path=""):
        """Default crawl: delegates to crawl_movies. Override in subclasses for TV-style crawling.

        Note: ``path`` other than ``""`` is diagnostic-only and not used in production.
        """
        yield from self.crawl_movies(path)

    def broad_scan_folders(self, path=""):
        """
        Broad scan: list only immediate subfolders of base_url + path,
        without crawling into files.

        Yields dicts: {type, rel_path, display_name, absolute_url,
                        is_year_folder, year, file_count}
        Used for incremental scanning — compare against scanned_folders to
        detect which folders are new or changed since last scan.
        """
        url = self.base_url + path
        ok, html, _error = self._safe_get(url)
        if not ok:
            return

        for link in _iter_links(html, url, self.base_url):
            display_name = link["display_name"]
            absolute_url = self._normalise(link["absolute_url"])
            rel = absolute_url.replace(self.base_url, "", 1)

            year = _extract_year_from_folder(display_name)

            yield {
                "type": "folder",
                "rel_path": rel,
                "display_name": display_name,
                "absolute_url": absolute_url,
                "is_year_folder": year is not None,
                "year": year,
                "file_count": 0,
            }

    def list_subfolders(self, path=""):
        """
        List immediate subfolders of base_url + path without crawling into files.

        Yields dicts: {rel_path, display_name, absolute_url}
        Used for incremental scanning: compare against scanned_folders to
        detect which folders are new or changed.
        """
        url = self.base_url + path
        ok, html, _error = self._safe_get(url)
        if not ok:
            return

        for link in _iter_links(html, url, self.base_url):
            absolute_url = self._normalise(link["absolute_url"])
            rel = absolute_url.replace(self.base_url, "", 1)

            yield {
                "rel_path": rel,
                "display_name": link["display_name"],
                "absolute_url": absolute_url,
            }



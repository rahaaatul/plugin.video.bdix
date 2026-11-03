"""
BDIX scrape.plugins.base — Abstract base class and shared utilities for scraper plugins.

Each plugin knows how to crawl a specific source server's folder structure
and extract video items with metadata.
"""

import re
from abc import ABC, abstractmethod
from typing import Generator

VIDEO_EXTENSIONS = (
    ".mp4",
    ".mkv",
    ".avi",
    ".mov",
    ".wmv",
    ".flv",
    ".webm",
    ".m4v",
    ".mpg",
    ".mpeg",
    ".3gp",
    ".ogv",
    ".ts",
    ".m2ts",
)

_YEAR_FOLDER_RE = re.compile(r"\((\d{4})\)")
_SHOW_FOLDER_RE = re.compile(
    r"^(.*?)\s*\(TV\s*(?:Mini\s*)?(?:Series|Documentary|Cartoon|Movie|Special|Anime|OVA|ONA)\s*(\d{4})",
    re.IGNORECASE,
)
# Loose match: folders with just a year, e.g. "70th Filmfare Awards (2025)"
_SHOW_FOLDER_RE_LOOSE = re.compile(
    r"^(.*?)\s*\((\d{4})\)", re.IGNORECASE
)
_EPISODE_RE = re.compile(r"[._-]S(\d{1,2})E(\d{1,2})[._-]", re.IGNORECASE)


def _quality_from_path(path):
    """Infer quality label from a folder or file path name."""
    lower = path.lower()
    if "2160p" in lower or "4k" in lower:
        return "2160p"
    if "1080p" in lower:
        return "1080p"
    if "720p" in lower:
        return "720p"
    if "480p" in lower:
        return "480p"
    return "sd"


def _is_video(filename):
    return filename.lower().endswith(VIDEO_EXTENSIONS)


def _is_folder(href, img_alt):
    return img_alt in ("folder", "folder-parent") or (href or "").endswith("/")


def _extract_year_from_folder(display_name):
    """Extract a 4-digit year from a folder name like '(2026)' or '(1995-1994)'."""
    match = _YEAR_FOLDER_RE.search(display_name)
    if match:
        return int(match.group(1))
    return None


def _parse_show_folder_name(display_name):
    """Extract show name and start year from a folder name like
    'A Discovery of Witches (TV Series 2018–2022) 1080p/'.

    Returns {'title': 'A Discovery of Witches', 'year': 2018} or None."""
    if "/" in display_name:
        display_name = display_name.rstrip("/").rsplit("/", 1)[-1]
    else:
        display_name = display_name.rstrip("/")

    match = _SHOW_FOLDER_RE.search(display_name)
    if not match:
        return None
    title = match.group(1).strip()
    title = title.rstrip(" -–—")
    year = int(match.group(2))
    return {"title": title, "year": year}


def _parse_show_folder_name_loose(display_name):
    """Loose show name match: folders with just a year, e.g.
    '70th Filmfare Awards (2025) 720p/'.

    Returns {'title': '70th Filmfare Awards', 'year': 2025} or None."""
    if "/" in display_name:
        display_name = display_name.rstrip("/").rsplit("/", 1)[-1]
    else:
        display_name = display_name.rstrip("/")

    match = _SHOW_FOLDER_RE_LOOSE.search(display_name)
    if not match:
        return None
    title = match.group(1).strip()
    title = title.rstrip(" -–—")
    year = int(match.group(2))
    return {"title": title, "year": year}


def _extract_season_number(display_name):
    """Extract season number from a folder name like 'Season 1/' or 'Season 02/'."""
    match = re.search(r"[Ss]eason\s*(\d{1,2})", display_name, re.IGNORECASE)
    if match:
        return int(match.group(1))
    return None


def _parse_episode_filename(filename):
    """Extract season and episode from a filename like
    'Show.Name.S01E01.1080p.mkv'.

    Returns {'season': 1, 'episode': 1} or None."""
    match = _EPISODE_RE.search(filename)
    if match:
        return {"season": int(match.group(1)), "episode": int(match.group(2))}
    return None


class BaseScraperPlugin(ABC):
    """Abstract interface for scraping video content from source servers.

    Each plugin knows how to crawl a specific source server's folder structure
    and extract video items with metadata.  Subclasses implement the crawl
    methods; shared parsing utilities live on this base class.
    """

    def __init__(self, http_client, base_url):
        self.http = http_client
        self.base_url = base_url.rstrip("/") + "/"

    @abstractmethod
    def crawl_movies(self, path="") -> Generator[dict, None, None]:
        """Yield movie video item dicts from path."""

    @abstractmethod
    def crawl_tv(self, path="", max_shows=0, max_seasons=0) -> Generator[dict, None, None]:
        """Yield TV episode item dicts from path."""

    @abstractmethod
    def broad_scan_folders(self, path="") -> Generator[dict, None, None]:
        """Yield folder entry dicts for incremental scanning."""

    @abstractmethod
    def can_handle(self, url: str) -> bool:
        """Return True if this plugin can handle the given URL."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable plugin name."""

    def _normalise(self, url):
        """Strip fragment/query, preserve existing percent-encoding."""
        from urllib.parse import urlparse

        parsed = urlparse(url)
        return parsed.scheme + "://" + parsed.netloc + parsed.path

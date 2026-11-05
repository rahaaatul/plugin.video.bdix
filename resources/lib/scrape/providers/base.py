"""Shared base class for provider plugins."""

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

_YEAR_FOLDER_RE = re.compile(r"(19\d\d|20\d\d)")
_SHOW_FOLDER_RE = re.compile(
    r"^(.*?)\s*\(TV\s*(?:Mini\s*)?(?:Series|Documentary|Cartoon|Movie|Special|Anime|OVA|ONA)\s*(\d{4})",
    re.IGNORECASE,
)
_SHOW_FOLDER_RE_LOOSE = re.compile(
    r"^(.*?)\s*\((\d{4})\)", re.IGNORECASE
)
_EPISODE_RE = re.compile(r"[._\s-]S(\d{1,2})E(\d{1,2})(?:[._\s-]|$)", re.IGNORECASE)


def _quality_from_path(path):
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
    match = _YEAR_FOLDER_RE.search(display_name)
    if match:
        return int(match.group(1))
    return None


def _parse_show_folder_name(display_name):
    if "/" in display_name:
        display_name = display_name.rstrip("/").rsplit("/", 1)[-1]
    else:
        display_name = display_name.rstrip("/")

    match = _SHOW_FOLDER_RE.search(display_name)
    if not match:
        return None
    title = match.group(1).strip().rstrip(" -–—")
    year = int(match.group(2))
    return {"title": title, "year": year}


def _parse_show_folder_name_loose(display_name):
    if "/" in display_name:
        display_name = display_name.rstrip("/").rsplit("/", 1)[-1]
    else:
        display_name = display_name.rstrip("/")

    match = _SHOW_FOLDER_RE_LOOSE.search(display_name)
    if not match:
        return None
    title = match.group(1).strip().rstrip(" -–—")
    year = int(match.group(2))
    return {"title": title, "year": year}


def _extract_season_number(display_name):
    match = re.search(r"[Ss]eason\s*(\d{1,2})", display_name, re.IGNORECASE)
    if match:
        return int(match.group(1))
    return None


def _parse_episode_filename(filename):
    match = _EPISODE_RE.search(filename)
    if match:
        return {"season": int(match.group(1)), "episode": int(match.group(2))}
    return None


class BaseScraperPlugin(ABC):
    server: str | None = None
    name: str | None = None
    setting_id: str | None = None

    def __init__(self, http_client, base_url, server=None):
        self.http = http_client
        self.base_url = base_url.rstrip("/") + "/"
        self.server = server or getattr(self.__class__, "server", None)

    @abstractmethod
    def crawl(self, path="") -> Generator[dict, None, None]:
        """Crawl from base_url + path and yield item dicts.

        path defaults to '' (root). Subpath parameters are reserved for
        diagnostic scripts (e.g., doctor.py) to trigger localized data repair.
        The pipeline always calls crawl('').
        """

    def can_handle(self, url: str) -> bool:
        return True

    def _normalise(self, url):
        from urllib.parse import urlparse

        parsed = urlparse(url)
        return parsed.scheme + "://" + parsed.netloc + parsed.path

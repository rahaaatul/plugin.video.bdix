"""DhakaFlix awards provider (loose year-match show folders, videos directly)."""
import re
from typing import Generator
from urllib.parse import unquote, urlparse

from resources.lib.scrape.providers.dhakaflix.crawler import (
    H5aiCrawler,
    _is_video,
    _iter_links,
    _quality_from_path,
)

_YEAR_RE = re.compile(r"\((\d{4})\)", re.IGNORECASE)


def _year_from_name(name):
    m = _YEAR_RE.search(name)
    return int(m.group(1)) if m else None


class DhakaFlixAwardsPlugin(H5aiCrawler):
    name = "dhakaflix-awards"

    def can_handle(self, url):
        return True

    def crawl_movies(self, path=""):
        yield from ()

    def crawl_tv(self, path="", max_shows=0, max_seasons=0):
        state = {"shows_crawled": 0}
        base_url = self.base_url + path
        yield from self._crawl(base_url, state, max_shows, max_seasons, set())

    def _crawl(self, url, state, max_shows, max_seasons, visited):
        if url in visited:
            return
        visited.add(url)
        ok, html, _ = self._safe_get(url)
        if not ok:
            return

        folders = [x for x in _iter_links(html, url, self.base_url) if x["is_folder"]]
        videos = [x for x in _iter_links(html, url, self.base_url) if not x["is_folder"] and _is_video(x["display_name"])]

        last_seg = url.rstrip("/").rsplit("/", 1)[-1]
        last_seg = unquote(last_seg)
        year = _year_from_name(last_seg)
        title = last_seg
        title = _YEAR_RE.sub("", title).strip().rstrip(" -–—")
        title = re.sub(r"\s*(720p|1080p|2160p|480p|4k)\s*$", "", title, flags=re.IGNORECASE).strip()
        if not title:
            title = last_seg

        if videos and year is not None:
            if max_shows and state["shows_crawled"] >= max_shows:
                return
            state["shows_crawled"] += 1
            ep_counter = 0
            for link in _iter_links(html, url, self.base_url):
                if link["is_folder"] or not _is_video(link["display_name"]):
                    continue
                ep_counter += 1
                absolute_url = self._normalise(link["absolute_url"])
                rel = absolute_url.replace(self.base_url, "", 1)
                yield {
                    "type": "episode",
                    "url": absolute_url,
                    "quality": _quality_from_path(absolute_url),
                    "server": urlparse(absolute_url).netloc,
                    "path": rel,
                    "show_title": title,
                    "show_year": year,
                    "season": year,
                    "episode": ep_counter,
                    "media_class": "show",
                }
            return

        for f in folders:
            child_url = self._normalise(f["absolute_url"])
            yield from self._crawl(child_url, state, max_shows, max_seasons, visited)

    def broad_scan_folders(self, path=""):
        yield from super().broad_scan_folders(path)


"""DhakaFlix WWE/AEW provider (year -> event -> videos)."""
import re
from typing import Generator
from urllib.parse import unquote, urlparse

from resources.lib.scrape.providers.base import _parse_show_folder_name_loose
from resources.lib.scrape.providers.dhakaflix.crawler import (
    H5aiCrawler,
    _is_video,
    _iter_links,
    _quality_from_path,
)

_DATE_RE = re.compile(r"\((\d{1,2})-(\d{1,2})-(\d{4})\)", re.IGNORECASE)


def _parse_date_show(display_name):
    m = _DATE_RE.search(display_name)
    if not m:
        return None
    title = display_name[:m.start()].strip().rstrip(" -–—")
    if not title:
        title = display_name
    year = int(m.group(3))
    return {"title": title, "year": year}


class DhakaFlixWWEPlugin(H5aiCrawler):
    name = "dhakaflix-wwe"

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
        show_info = _parse_date_show(last_seg)
        if show_info is None:
            show_info = _parse_show_folder_name_loose(last_seg)

        if videos and show_info is not None:
            if max_shows and state["shows_crawled"] >= max_shows:
                return
            state["shows_crawled"] += 1
            season = show_info.get("year") or 1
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
                    "show_title": show_info["title"],
                    "show_year": show_info["year"],
                    "season": season,
                    "episode": ep_counter,
                    "media_class": "show",
                }
            return

        for f in folders:
            child_url = self._normalise(f["absolute_url"])
            child_name = f["display_name"]
            if _parse_date_show(child_name) is not None or _parse_show_folder_name_loose(child_name) is not None:
                if max_shows and state["shows_crawled"] >= max_shows:
                    break
                yield from self._crawl(child_url, state, max_shows, max_seasons, visited)
            else:
                yield from self._crawl(child_url, state, max_shows, max_seasons, visited)

    def broad_scan_folders(self, path=""):
        yield from super().broad_scan_folders(path)


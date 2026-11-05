"""DhakaFlix TV specials & shows provider."""

import re
from urllib.parse import unquote

from resources.lib.scrape.providers.dhakaflix.crawler import (
    H5aiCrawler,
    _iter_links,
)

_YEAR_RE = re.compile(r"(19\d\d|20\d\d)")


def _year_from_name(name):
    match = _YEAR_RE.search(name or "")
    return int(match.group(1)) if match else None


def _clean_title(name):
    name = re.sub(r"\s*\([^)]*\)", "", name or "")
    name = re.sub(r"\s*(720p|1080p|2160p|480p|4k)\s*$", "", name, flags=re.IGNORECASE)
    return name.strip() or (name or "").strip()


class DhakaFlixTvSpecialsShowsPlugin(H5aiCrawler):
    def crawl(self, path=""):
        state = {"shows_crawled": 0}
        base_url = self.base_url + path
        ok, html, _ = self._safe_get(base_url)
        if not ok:
            return
        visited = set()
        visited.add(self._normalise(base_url))

        for link in _iter_links(html, base_url, self.base_url):
            if not link["is_folder"]:
                continue
            last_seg = unquote(link["display_name"].rstrip("/").rsplit("/", 1)[-1])
            show_info = {
                "title": _clean_title(last_seg),
                "year": _year_from_name(last_seg),
            }
            yield from self._crawl_show_folder(link["rel_path"], show_info, visited, 0, state)

    # Inherit _crawl_show_folder from H5aiCrawler

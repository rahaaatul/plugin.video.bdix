"""DhakaFlix documentaries provider (mixed movie/show)."""

from resources.lib.scrape.providers.dhakaflix.crawler import H5aiCrawler


def _is_show_item(item):
    path = (item.get("path") or "").lower()
    if "season" in path:
        return True
    if item.get("season") is not None or item.get("episode") is not None:
        return True
    if item.get("show_title"):
        return True
    return False


class DhakaFlixDocumentariesPlugin(H5aiCrawler):
    name = "dhakaflix-documentaries"

    def can_handle(self, url):
        return True

    def crawl_movies(self, path=""):
        for item in super().crawl_movies(path):
            item = dict(item)
            if _is_show_item(item):
                continue
            item["media_class"] = "movie"
            yield item

    def crawl_tv(self, path="", max_shows=0, max_seasons=0):
        for item in super().crawl_tv(path, max_shows=max_shows, max_seasons=max_seasons):
            item = dict(item)
            if not _is_show_item(item):
                continue
            item["media_class"] = "show"
            yield item

    def broad_scan_folders(self, path=""):
        yield from super().broad_scan_folders(path)


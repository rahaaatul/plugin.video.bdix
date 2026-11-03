"""DhakaFlix documentary provider (mixed movie/show)."""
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


class DhakaFlixDocumentaryPlugin(H5aiCrawler):
    def crawl(self, path=""):
        for item in super().crawl_movies(path):
            item = dict(item)
            if _is_show_item(item):
                continue
            yield item
        for item in super().crawl_tv(path, max_shows=0, max_seasons=0):
            item = dict(item)
            if not _is_show_item(item):
                continue
            yield item

    def broad_scan_folders(self, path=""):
        yield from super().broad_scan_folders(path)

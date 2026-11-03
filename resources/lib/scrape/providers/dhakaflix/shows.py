"""DhakaFlix TV shows provider."""

from resources.lib.scrape.providers.dhakaflix.crawler import H5aiCrawler


class DhakaFlixShowsPlugin(H5aiCrawler):
    name = "dhakaflix-shows"

    def can_handle(self, url):
        return True

    def crawl_movies(self, path=""):
        yield from ()

    def crawl_tv(self, path="", max_shows=0, max_seasons=0):
        for item in super().crawl_tv(path, max_shows=max_shows, max_seasons=max_seasons):
            item = dict(item)
            item["media_class"] = "show"
            yield item

    def broad_scan_folders(self, path=""):
        yield from super().broad_scan_folders(path)


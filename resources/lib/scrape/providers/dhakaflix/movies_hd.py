"""DhakaFlix 1080p movies provider."""

from resources.lib.scrape.providers.dhakaflix.crawler import H5aiCrawler


class DhakaFlixMoviesHdPlugin(H5aiCrawler):
    name = "dhakaflix-movies-hd"

    def can_handle(self, url):
        return True

    def crawl_movies(self, path=""):
        for item in super().crawl_movies(path):
            item = dict(item)
            item["media_class"] = "movie"
            yield item

    def crawl_tv(self, path="", max_shows=0, max_seasons=0):
        yield from ()

    def broad_scan_folders(self, path=""):
        yield from super().broad_scan_folders(path)


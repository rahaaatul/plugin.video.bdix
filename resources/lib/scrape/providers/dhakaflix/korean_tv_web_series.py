"""DhakaFlix Korean Tv Web Series provider."""

from resources.lib.scrape.providers.dhakaflix.crawler import H5aiCrawler


class DhakaFlixKoreanTvWebSeriesPlugin(H5aiCrawler):
    def crawl(self, path=""):
        yield from super().crawl_tv(path, max_shows=0, max_seasons=0)

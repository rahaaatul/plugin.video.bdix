"""DhakaFlix Animation Movies provider."""

from resources.lib.scrape.providers.dhakaflix.crawler import H5aiCrawler


class DhakaFlixAnimationMoviesPlugin(H5aiCrawler):
    def crawl(self, path=""):
        yield from super().crawl_movies(path)

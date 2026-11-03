"""DhakaFlix Animation Movies 1080P provider."""

from resources.lib.scrape.providers.dhakaflix.crawler import H5aiCrawler


class DhakaFlixAnimationMovies1080pPlugin(H5aiCrawler):
    def crawl(self, path=""):
        yield from super().crawl_movies(path)

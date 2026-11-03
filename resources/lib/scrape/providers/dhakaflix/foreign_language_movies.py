"""DhakaFlix Foreign Language Movies provider."""

from resources.lib.scrape.providers.dhakaflix.crawler import H5aiCrawler


class DhakaFlixForeignLanguageMoviesPlugin(H5aiCrawler):
    def crawl(self, path=""):
        yield from super().crawl_movies(path)

"""DhakaFlix Foreign Language Movies provider.

Language-grouped: language folders -> movie folders -> video files.
"""

from resources.lib.scrape.providers.dhakaflix.crawler import H5aiCrawler


class DhakaFlixForeignLanguageMoviesPlugin(H5aiCrawler):
    def crawl(self, path=""):
        yield from self.crawl_movies(path)

    def crawl_movies(self, path=""):
        visited = set()
        yield from self.crawl_flat_movies(self.base_url + path, visited)

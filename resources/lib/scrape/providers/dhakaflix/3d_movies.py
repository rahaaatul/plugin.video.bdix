"""DhakaFlix 3D Movies provider.

The 3D Movies source is laid out as a flat list of per-movie folders
(each folder holds a single video file plus artwork), rather than the
year-grouped layout used by the other movie sources.
"""

from resources.lib.scrape.providers.dhakaflix.crawler import H5aiCrawler


class DhakaFlix3dMoviesPlugin(H5aiCrawler):
    def crawl(self, path=""):
        yield from self.crawl_movies(path)

    def crawl_movies(self, path=""):
        visited = set()
        yield from self.crawl_flat_movies(self.base_url + path, visited)

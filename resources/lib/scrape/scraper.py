"""
BDIX H5aiScraper — backward-compatible wrapper around H5aiPlugin.

New code should use resources.lib.scrape.plugins directly.  This module
is kept for existing imports (movie_pipeline, tv_pipeline, incremental,
doctor).
"""

# Re-export module-level functions used by other modules
from resources.lib.scrape.plugins.base import (  # noqa: F401
    _extract_season_number,
    _is_folder,
    _is_video,
    _parse_episode_filename,
    _parse_show_folder_name,
    _quality_from_path,
)
from resources.lib.scrape.plugins.h5ai import H5aiPlugin, _iter_links  # noqa: F401


class H5aiScraper:
    """Crawls an h5ai directory listing year-by-year, latest first.

    Thin wrapper around H5aiPlugin for backward compatibility.
    """

    def __init__(self, http_client, base_url):
        self._plugin = H5aiPlugin(http_client, base_url)
        self.http = http_client
        self.base_url = self._plugin.base_url

    def scrape(self, path=""):
        """Yield movie video item dicts, grouped by year folder."""
        return self._plugin.crawl_movies(path)

    def scrape_tv(self, path="", max_shows=0, max_seasons=0):
        """Yield TV episode item dicts."""
        return self._plugin.crawl_tv(path, max_shows=max_shows, max_seasons=max_seasons)

    def broad_scan_folders(self, path=""):
        """Yield folder entry dicts for incremental scanning."""
        return self._plugin.broad_scan_folders(path)

    def list_subfolders(self, path=""):
        """List immediate subfolders without crawling into files."""
        return self._plugin.list_subfolders(path)

    def _normalise(self, url):
        return self._plugin._normalise(url)

    # Delegate internal crawl methods for any code that calls them directly
    def _crawl_year(self, year_rel_path, year, visited):
        return self._plugin._crawl_year(year_rel_path, year, visited)

    def _crawl_show_folder(self, show_rel_path, show_info, visited):
        return self._plugin._crawl_show_folder(show_rel_path, show_info, visited)

    def _crawl_season_folder(self, season_rel_path, show_info, season_num, visited):
        return self._plugin._crawl_season_folder(
            season_rel_path, show_info, season_num, visited
        )

    def _crawl_alpha_folder(self, alpha_rel_path, visited):
        return self._plugin._crawl_alpha_folder(alpha_rel_path, visited)

    def _list_year_folders(self, rel_path, visited):
        return self._plugin._crawl_year_from_base(rel_path, visited)

    @staticmethod
    def _alpha_sort_key(display_name):
        return H5aiPlugin._alpha_sort_key(display_name)

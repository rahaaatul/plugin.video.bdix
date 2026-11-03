"""
BDIX scrape.plugins.registry — PluginRegistry for scraper plugins.

Maps server URLs to the appropriate scraper plugin class.
"""

from urllib.parse import urlparse

from resources.lib.scrape.plugins.base import BaseScraperPlugin
from resources.lib.scrape.plugins.h5ai import H5aiPlugin


class PluginRegistry:
    """Registry of scraper plugin classes keyed by URL matching."""

    def __init__(self):
        self._plugins: list[type[BaseScraperPlugin]] = []

    def register(self, plugin_class: type[BaseScraperPlugin]):
        """Register a plugin class.  Instantiated lazily per URL."""
        self._plugins.append(plugin_class)
        return plugin_class

    def get_plugin(self, http_client, base_url: str) -> BaseScraperPlugin | None:
        """Return an instantiated plugin that can handle the given base URL."""
        for plugin_class in self._plugins:
            plugin = plugin_class(http_client, base_url)
            if plugin.can_handle(base_url):
                return plugin
        return None

    def get_plugin_for_url(self, http_client, url: str) -> BaseScraperPlugin | None:
        """Return an instantiated plugin that can handle the given URL."""
        parsed = urlparse(url)
        base_url = f"{parsed.scheme}://{parsed.netloc}/"
        return self.get_plugin(http_client, base_url)


# Global registry instance
registry = PluginRegistry()
registry.register(H5aiPlugin)

__all__ = ["PluginRegistry", "registry"]

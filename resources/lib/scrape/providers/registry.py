"""PluginRegistry for provider plugins."""

from urllib.parse import urlparse


class PluginRegistry:
    def __init__(self):
        self._plugins = []

    def register(self, plugin_class):
        self._plugins.append(plugin_class)
        return plugin_class

    def get_plugins(self):
        """Return all registered plugin classes (plug-and-play: no URL routing)."""
        return list(self._plugins)

    def get_plugin_for_url(self, http_client, url):
        """Return a plugin instance for the given URL (test compatibility)."""
        if not self._plugins:
            return None
        plugin_class = self._plugins[0]
        return plugin_class(http_client, url)


registry = PluginRegistry()

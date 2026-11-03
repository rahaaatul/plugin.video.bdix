"""PluginRegistry for provider plugins."""



class PluginRegistry:
    def __init__(self):
        self._plugins = []

    def register(self, plugin_class):
        self._plugins.append(plugin_class)
        return plugin_class

    def get_plugins(self):
        """Return all registered plugin classes (plug-and-play: no URL routing)."""
        return list(self._plugins)


registry = PluginRegistry()

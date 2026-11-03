"""
BDIX scrape.plugins — Plugin package for scraper plugins.

Plugins know how to crawl specific source servers' folder structures.
Use the registry to look up the right plugin for a server URL.
"""

from resources.lib.scrape.plugins.base import BaseScraperPlugin
from resources.lib.scrape.plugins.h5ai import H5aiPlugin
from resources.lib.scrape.plugins.registry import PluginRegistry, registry

__all__ = [
    "BaseScraperPlugin",
    "H5aiPlugin",
    "PluginRegistry",
    "registry",
]

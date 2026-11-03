"""BDIX server configuration — sourced from scrape providers."""

from resources.lib.scrape.providers import registry


def _collect_servers():
    servers = []
    for plugin_class in registry.get_plugins():
        srv = getattr(plugin_class, "server", None)
        if srv and srv not in servers:
            servers.append(srv)
    return servers


SERVERS = _collect_servers()

__all__ = ["SERVERS"]

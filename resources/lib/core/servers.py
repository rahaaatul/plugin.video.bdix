"""BDIX server configuration — sourced from scrape providers."""

from resources.lib.scrape.providers import registry


def _collect_servers():
    servers = []
    for plugin_class in registry.get_plugins():
        srvs = getattr(plugin_class, "servers", []) or []
        for s in srvs:
            if s not in servers:
                servers.append(s)
    return servers


SERVERS = _collect_servers()

__all__ = ["SERVERS"]

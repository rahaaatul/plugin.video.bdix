"""BDIX scrape.providers — pluggable provider architecture."""

from resources.lib.scrape.providers import provider_loader  # noqa: E402
from resources.lib.scrape.providers.registry import registry  # noqa: E402

loader = provider_loader

__all__ = [
    "loader",
    "provider_loader",
    "registry",
]

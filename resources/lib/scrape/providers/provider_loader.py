"""Loads providers from catalog.json and registers plugin classes."""

import importlib
import json
from pathlib import Path

from resources.lib.scrape.providers.base import BaseScraperPlugin
from resources.lib.scrape.providers.registry import registry

_PROVIDERS_DIR = Path(__file__).resolve().parent


def _load_catalog():
    catalog_path = _PROVIDERS_DIR / "catalog.json"
    with open(catalog_path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_providers():
    """Read catalog.json, then each provider's manifest.json, import modules,
    register plugin classes, and attach each module's server list."""
    try:
        catalog = _load_catalog()
    except (OSError, ValueError):
        return registry

    if isinstance(catalog, list):
        providers = catalog
    else:
        providers = catalog.get("providers", [])

    for provider in providers:
        if not provider.get("enabled", True):
            continue
        plugin_id = provider.get("id")
        if not plugin_id:
            continue

        provider_dir = _PROVIDERS_DIR / plugin_id
        if not provider_dir.is_dir():
            continue

        manifest_path = provider_dir / "manifest.json"
        modules = None
        if manifest_path.exists():
            try:
                with open(manifest_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict) and isinstance(data.get("modules"), list):
                    modules = data.get("modules")
            except (OSError, ValueError):
                modules = None

        if modules is None:
            modules = [
                {"id": p.stem, "enabled": True, "server": None}
                for p in sorted(provider_dir.glob("*.py"))
                if p.stem not in ("__init__", "base", "crawler")
            ]

        for mod_entry in modules:
            if not mod_entry.get("enabled", True):
                continue
            module_id = mod_entry.get("id")
            if not module_id:
                continue
            module_path = f"resources.lib.scrape.providers.{plugin_id}.{module_id}"
            try:
                module = importlib.import_module(module_path)
            except ImportError:
                continue
            for attr_name in dir(module):
                obj = getattr(module, attr_name, None)
                if (
                    isinstance(obj, type)
                    and issubclass(obj, BaseScraperPlugin)
                    and obj is not BaseScraperPlugin
                    and attr_name.endswith("Plugin")
                ):
                    _srv = mod_entry.get("server")
                    obj.server = _srv if isinstance(_srv, str) else None
                    obj.name = f"{plugin_id}-{module_id}"
                    obj.setting_id = f"provider.{plugin_id}.{module_id}"
                    registry.register(obj)
    return registry


load_providers()

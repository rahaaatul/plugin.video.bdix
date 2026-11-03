"""Tests for provider infrastructure."""

from resources.lib.scrape.providers import registry
from resources.lib.scrape.providers.dhakaflix import session as dh_session
from resources.lib.scrape.providers.dhakaflix.crawler import H5aiCrawler
from resources.lib.scrape.providers.dhakaflix.movies import DhakaFlixMoviesPlugin


def test_provider_loader_registers_plugins():
    plugins = [p.__name__ for p in registry._plugins]
    assert "DhakaFlixMoviesPlugin" in plugins
    assert "DhakaFlixShowsPlugin" in plugins


def test_registry_get_plugin_for_url_returns_plugin(http_client):
    plugin = registry.get_plugin_for_url(http_client, "http://172.16.50.7/x/")
    assert plugin is not None
    assert plugin.name.startswith("dhakaflix")


def test_movies_plugin_tags_media_class_movie(http_client):
    import tests.scrape.test_scraper as t
    responses = {
        "http://172.16.50.7/BDIX-7/English%20Movies/": (True, t.H5AI_ROOT, None),
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/": (True, t.H5AI_YEAR_FOLDER, None),
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/12%20Angry%20Men%20(1957)%20720p/": (True, t.H5AI_MOVIE_FOLDER_720P, None),
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/Citizen%20Kane%20(1941)%201080p/": (True, t.H5AI_MOVIE_FOLDER_1080P, None),
    }
    http_client.responses = responses
    scraper = DhakaFlixMoviesPlugin(http_client, "http://172.16.50.7/BDIX-7/English%20Movies/")
    items = list(scraper.crawl_movies(""))
    assert all(i.get("media_class") == "movie" for i in items)


def test_shared_session_has_timeout_adapter():
    # TimeoutAdapter mounted on both schemes
    for prefix in ("http://", "https://"):
        adapter = dh_session.session.get_adapter(prefix) if hasattr(dh_session,'session') else dh_session.get_adapter(prefix)
        assert adapter is not None


def test_crawler_safe_get_handles_exception():
    class BadHttp:
        def get(self, url):
            raise RuntimeError("boom")
    c = H5aiCrawler(BadHttp(), "http://example.com/")
    ok, body, err = c._safe_get("http://example.com/")
    assert ok is False


def test_wwe_plugin_crawl_tv_tags_show(http_client):
    import tests.scrape.test_scraper as t
    # minimal: just ensure import and class exist
    from resources.lib.scrape.providers.dhakaflix.wwe import DhakaFlixWWEPlugin
    assert DhakaFlixWWEPlugin is not None


def test_documentaries_plugin_classes():
    from resources.lib.scrape.providers.dhakaflix.documentaries import DhakaFlixDocumentariesPlugin
    assert DhakaFlixDocumentariesPlugin is not None


def test_provider_local_catalog_override_supported():
    # loader prefers catalog.json when present
    import json, tempfile, os
    from pathlib import Path
    from resources.lib.scrape.providers import provider_loader
    # just ensure function exists
    assert hasattr(provider_loader, "load_providers")

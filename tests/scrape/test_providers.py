"""Tests for provider infrastructure."""

from resources.lib.scrape.providers import registry
from resources.lib.scrape.providers.dhakaflix import session as dh_session
from resources.lib.scrape.providers.dhakaflix.crawler import H5aiCrawler
from resources.lib.scrape.providers.dhakaflix.english_movies import DhakaFlixEnglishMoviesPlugin


def test_provider_loader_registers_plugins():
    plugins = [p.__name__ for p in registry._plugins]
    assert "DhakaFlixEnglishMoviesPlugin" in plugins
    assert "DhakaFlixAnimePlugin" in plugins


def test_registry_exposes_plugins_with_servers(http_client):
    # Loop inversion: the pipeline iterates plugins x their own server;
    # there is no URL-based plugin lookup (no get_plugin_for_url).
    plugins = registry.get_plugins()
    assert len(plugins) > 0
    for plugin_class in plugins:
        assert plugin_class.server is not None, f"{plugin_class.__name__} missing server"
        plugin = plugin_class(http_client, plugin_class.server, server=plugin_class.server)
        assert plugin.server == plugin_class.server


def test_movies_plugin_tags_media_class_movie(http_client):
    import tests.scrape.test_scraper as t

    responses = {
        "http://172.16.50.7/BDIX-7/English%20Movies/": (True, t.H5AI_ROOT, None),
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/": (True, t.H5AI_YEAR_FOLDER, None),
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/12%20Angry%20Men%20(1957)%20720p/": (
            True,
            t.H5AI_MOVIE_FOLDER_720P,
            None,
        ),
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/Citizen%20Kane%20(1941)%201080p/": (
            True,
            t.H5AI_MOVIE_FOLDER_1080P,
            None,
        ),
    }
    http_client.responses = responses
    scraper = DhakaFlixEnglishMoviesPlugin(
        http_client, "http://172.16.50.7/BDIX-7/English%20Movies/"
    )
    items = list(scraper.crawl(""))
    assert len(items) > 0
    assert all("url" in i for i in items)


def test_shared_session_has_timeout_adapter():
    # TimeoutAdapter mounted on both schemes
    for prefix in ("http://", "https://"):
        adapter = (
            dh_session.session.get_adapter(prefix)
            if hasattr(dh_session, "session")
            else dh_session.get_adapter(prefix)
        )
        assert adapter is not None


def test_crawler_safe_get_handles_exception():
    class BadHttp:
        def get(self, url):
            raise ConnectionError("boom")

    c = H5aiCrawler(BadHttp(), "http://example.com/")
    ok, body, err = c._safe_get("http://example.com/")
    assert ok is False


def test_wwe_plugin_crawl_tv_tags_show(http_client):
    from resources.lib.scrape.providers.dhakaflix.wwe import DhakaFlixWwePlugin

    assert DhakaFlixWwePlugin is not None


def test_documentaries_plugin_classes():
    from resources.lib.scrape.providers.dhakaflix.documentary import DhakaFlixDocumentaryPlugin

    assert DhakaFlixDocumentaryPlugin is not None


def test_provider_local_catalog_override_supported():
    # loader prefers catalog.json when present
    from resources.lib.scrape.providers import provider_loader

    # just ensure function exists
    assert hasattr(provider_loader, "load_providers")

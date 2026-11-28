"""
TDD tests for resources/lib/core.settings — get_setting*, pseudo_id, get_servers.
"""

import xbmcaddon

from resources.lib.core.settings import pseudo_id


def test_is_debug_enabled_false_by_default():
    from resources.lib.core.settings import is_debug_enabled

    addon = xbmcaddon.Addon()
    assert is_debug_enabled(addon) is False


def test_is_debug_enabled_true_when_setting_true():
    from resources.lib.core.settings import is_debug_enabled

    addon = xbmcaddon.Addon()
    addon.getSetting = lambda key: "true" if key == "debug" else ""
    assert is_debug_enabled(addon) is True


def test_pseudo_id_is_negative_int():
    """pseudo_id returns a negative 32-bit integer."""
    result = pseudo_id("some text")
    assert isinstance(result, int)
    assert result < 0


def test_pseudo_id_is_stable():
    """Same input always produces same pseudo_id."""
    assert pseudo_id("hello") == pseudo_id("hello")


def test_pseudo_id_differs_for_different_input():
    """Different inputs produce different pseudo_ids (usually)."""
    assert pseudo_id("hello") != pseudo_id("world")


def test_scrape_notify_frequency_default():
    from resources.lib.core.settings import get_scrape_notify_frequency

    addon = xbmcaddon.Addon()
    assert get_scrape_notify_frequency(addon) == "minimal"


def test_scrape_notify_frequency_parses_enum():
    from resources.lib.core.settings import get_scrape_notify_frequency

    addon = xbmcaddon.Addon()
    addon.getSetting = lambda key: "aggressive" if key == "scrape_notify_frequency" else ""
    assert get_scrape_notify_frequency(addon) == "aggressive"


def test_scrape_notify_frequency_invalid_defaults_minimal():
    from resources.lib.core.settings import get_scrape_notify_frequency

    addon = xbmcaddon.Addon()
    addon.getSetting = lambda key: "bogus" if key == "scrape_notify_frequency" else ""
    assert get_scrape_notify_frequency(addon) == "minimal"


def test_batch_size_default():
    from resources.lib.core.settings import get_scrape_notify_batch_size

    addon = xbmcaddon.Addon()
    assert get_scrape_notify_batch_size(addon) == 10


def test_batch_size_parses_int():
    from resources.lib.core.settings import get_scrape_notify_batch_size

    addon = xbmcaddon.Addon()
    addon.getSetting = lambda key: "20" if key == "scrape_notify_batch_size" else ""
    assert get_scrape_notify_batch_size(addon) == 20


def test_batch_size_invalid_defaults_ten():
    from resources.lib.core.settings import get_scrape_notify_batch_size

    addon = xbmcaddon.Addon()
    addon.getSetting = lambda key: "notanumber" if key == "scrape_notify_batch_size" else ""
    assert get_scrape_notify_batch_size(addon) == 10


def test_index_prompt_shown_default_false():
    from resources.lib.core.settings import is_first_run_index_prompt_shown

    addon = xbmcaddon.Addon()
    assert is_first_run_index_prompt_shown(addon) is False


def test_index_prompt_shown_set_true():
    from resources.lib.core.settings import mark_index_prompt_shown

    addon = xbmcaddon.Addon()
    mark_index_prompt_shown(addon, True)
    assert addon.getSetting("index_prompt_shown") == "true"

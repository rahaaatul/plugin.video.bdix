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

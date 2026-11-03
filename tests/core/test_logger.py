import types
import xbmc
import xbmcaddon


def _reset():
    xbmc.log_calls.clear()


def test_log_gates_debug_when_disabled():
    _reset()
    from resources.lib.core import logger
    addon = xbmcaddon.Addon()
    addon.getSetting = lambda key: ""
    logger.log("hello", addon=addon)
    assert len(xbmc.log_calls) == 0


def test_log_emits_debug_when_enabled():
    _reset()
    from resources.lib.core import logger
    addon = xbmcaddon.Addon()
    addon.getSetting = lambda key: "true" if key == "debug" else ""
    logger.log("hello", addon=addon)
    assert len(xbmc.log_calls) == 1


def test_log_always_emits_warning():
    _reset()
    from resources.lib.core import logger
    addon = xbmcaddon.Addon()
    addon.getSetting = lambda key: ""
    logger.log("boom", level=xbmc.LOGWARNING, addon=addon)
    assert len(xbmc.log_calls) == 1


def test_log_prefixes_message():
    _reset()
    from resources.lib.core import logger
    addon = xbmcaddon.Addon()
    addon.getSetting = lambda key: "true" if key == "debug" else ""
    logger.log("hi", addon=addon)
    assert "BDIX:" in str(xbmc.log_calls[0][0])


def test_log_noop_when_xbmc_none(monkeypatch):
    _reset()
    import resources.lib.core.logger as logger_mod
    monkeypatch.setattr(logger_mod, "xbmc", None)
    logger_mod.log("x")


def test_log_unicode_fallback_retries_with_str(monkeypatch):
    _reset()
    import resources.lib.core.logger as logger_mod

    calls = []

    def fake_log(msg, level=0):
        calls.append((msg, level))
        raise UnicodeEncodeError("utf-8", msg, 0, 1, "boom")

    monkeypatch.setattr(
        logger_mod, "xbmc", types.SimpleNamespace(LOGDEBUG=0, log=fake_log)
    )
    from resources.lib.core import logger

    addon = xbmcaddon.Addon()
    addon.getSetting = lambda key: "true" if key == "debug" else ""
    logger.log("café", addon=addon)
    assert len(calls) == 2
    assert isinstance(calls[1][0], str)

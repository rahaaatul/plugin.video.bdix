"""
Pytest configuration for BDIX test suite.

Inserts resources/lib/ onto sys.path and provides shared Kodi module mocks
plus a FakeHttpClient fixture, mirroring the existing pattern in
resources/lib/tests/.
"""

import os
import sys
import types

import pytest

# --- Make resources/lib importable (same pattern as resources/lib/tests/) ---
LIB_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "resources", "lib")
sys.path.insert(0, LIB_DIR)


# --- Mock Kodi modules so lib modules can be imported outside Kodi ---
class _MockXbmc:
    LOGDEBUG = 0
    LOGINFO = 1
    LOGWARNING = 2
    LOGERROR = 3
    LOGFATAL = 4
    LOGNONE = 5

    def __init__(self):
        self.log_calls = []

    def log(self, msg, level=0):
        self.log_calls.append((msg, level))

    def executebuiltin(self, command, *a, **k):
        pass

    def getCondVisibility(self, condition):
        return False


class _MockXbmcvfs:
    @staticmethod
    def translatePath(path):
        return path

    @staticmethod
    def mkdir(path):
        pass

    @staticmethod
    def exists(path):
        return False

    @staticmethod
    def listdir(path):
        return ([], [])


class _MockXbmcAddon:
    def __init__(self):
        self._settings = {}

    def getAddonInfo(self, key):
        return {
            "id": "plugin.video.bdix",
            "name": "BDIX",
            "version": "1.0.0",
            "path": "",
        }.get(key, "")

    def getSetting(self, key):
        return self._settings.get(key, "")

    def setSetting(self, key, value):
        self._settings[key] = value
        return True


class _MockXbmcGui:
    NOTIFICATION_ERROR = 1
    NOTIFICATION_INFO = 2
    NOTIFICATION_WARNING = 3

    class DialogProgressBG:
        def __init__(self):
            self.created = []
            self.updated = []
            self.closed = False

        def create(self, *a, **k):
            self.created.append((a, k))

        def update(self, *a, **k):
            self.updated.append((a, k))

        def close(self):
            self.closed = True

    class ListItem:
        def __init__(self, label="", path=""):
            self.label = label
            self.path = path
            self.properties = {}
            self.info = {}
            self.art = {}
            self.mimetype = None

        def setProperty(self, k, v):
            self.properties[k] = v

        def setInfo(self, t, d):
            self.info = d

        def setArt(self, d):
            self.art = d

        def setMimeType(self, m):
            self.mimetype = m

    class Dialog:
        def __init__(self):
            self.notification_calls = []

        def notification(self, *a, **k):
            self.notification_calls.append((a, k))

        def yesno(self, *a, **k):
            return True

        def select(self, *a, **k):
            return -1

    class DialogProgress:
        def create(self, *a, **k):
            pass

        def close(self):
            pass

        def iscanceled(self):
            return False

        def update(self, *a, **k):
            pass


class _MockXbmcPlugin:
    SORT_METHOD_TITLE = 0
    SORT_METHOD_VIDEO_YEAR = 1

    def setContent(self, *a, **k):
        pass

    def addSortMethod(self, *a, **k):
        pass

    def addDirectoryItem(self, *a, **k):
        pass

    def endOfDirectory(self, *a, **k):
        pass

    def setResolvedUrl(self, *a, **k):
        pass


sys.modules["xbmc"] = _MockXbmc()  # pyrefly: ignore[unsupported-operation]
sys.modules["xbmcgui"] = _MockXbmcGui()  # pyrefly: ignore[unsupported-operation]
sys.modules["xbmcplugin"] = _MockXbmcPlugin()  # pyrefly: ignore[unsupported-operation]
sys.modules["xbmcaddon"] = types.ModuleType("xbmcaddon")  # pyrefly: ignore[unsupported-operation]
sys.modules["xbmcaddon"].Addon = _MockXbmcAddon  # pyrefly: ignore[missing-attribute]
sys.modules["xbmcvfs"] = _MockXbmcvfs()  # pyrefly: ignore[unsupported-operation]


# --- Fake HTTP client fixture ---
class FakeHttpClient:
    """Returns canned responses keyed by URL."""

    def __init__(self, responses=None):
        self.responses = responses or {}
        self.calls = []

    def get(self, url, timeout=None, headers=None, params=None):
        self.calls.append(("GET", url, params))
        if params:
            import urllib.parse

            query = urllib.parse.urlencode(params)
            separator = "&" if "?" in url else "?"
            url = url + separator + query
        response = self.responses.get(url)
        if response is None:
            return False, "", "not found"
        if isinstance(response, tuple):
            return response  # (ok, body, error)
        return True, response, None  # just body string

    def head(self, url, timeout=None, headers=None):
        self.calls.append(("HEAD", url, None))
        response = self.responses.get(url)
        if response is None:
            return False, 0, "not found"
        if isinstance(response, tuple):
            return (True, 200, None)
        return True, 200, None

    def post(self, url, timeout=None, headers=None, json_data=None):
        self.calls.append(("POST", url, None))
        response = self.responses.get(url)
        if response is None:
            return False, "", "not found"
        if isinstance(response, tuple):
            return response
        return True, response, None


@pytest.fixture
def http_client():
    """FakeHttpClient with no pre-configured responses."""
    return FakeHttpClient()

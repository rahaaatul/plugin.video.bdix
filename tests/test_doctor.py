"""
TDD tests for resources/lib/doctor.py
"""

from resources.lib.doctor import Doctor, _normalise_name, _similarity


def test_normalise_name():
    """_normalise_name strips non-alphanumerics and lowercases."""
    assert _normalise_name("Hello World!") == "helloworld"
    assert _normalise_name("A-B.C") == "abc"
    assert _normalise_name("") == ""


def test_similarity():
    """_similarity returns 0 for empty strings and 1.0 for identical."""
    assert _similarity("", "") == 0.0
    assert _similarity("hello", "hello") == 1.0
    assert _similarity("hello", "world") > 0.0  # share 'l', 'o'
    assert _similarity("hello", "xyzzy") == 0.0  # no common chars
    assert 0.0 < _similarity("hello", "helo") < 1.0


def test_doctor_instantiates():
    """Doctor can be instantiated with mock http and db."""

    class MockDB:
        def get_all_media_sources(self):
            return []

        def get_all_tv_sources(self):
            return []

    class MockHttp:
        def head(self, url, timeout=10):
            return True, 200, None

        def get(self, url, timeout=10):
            return True, "", None

    doctor = Doctor(MockHttp(), MockDB())
    assert doctor.threshold == 0.75
    results = doctor.run()
    assert results["checked"] == 0
    assert results["ok"] == 0

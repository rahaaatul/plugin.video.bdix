"""
TDD tests for resources/lib/core.schedule

Pure scheduling logic — no xbmc imports, no network calls.
"""

import time

from resources.lib.core.schedule import interval_to_seconds, is_scrape_due, parse_interval_setting


class TestIntervalToSeconds:
    """Convert interval type + value to seconds."""

    def test_hours(self):
        assert interval_to_seconds("hours", 1) == 3600
        assert interval_to_seconds("hours", 6) == 21600
        assert interval_to_seconds("hours", 24) == 86400

    def test_days(self):
        assert interval_to_seconds("days", 1) == 86400
        assert interval_to_seconds("days", 7) == 604800

    def test_weeks(self):
        assert interval_to_seconds("weeks", 1) == 604800
        assert interval_to_seconds("weeks", 2) == 1209600

    def test_months(self):
        assert interval_to_seconds("months", 1) == 2592000
        assert interval_to_seconds("months", 3) == 7776000

    def test_zero_interval(self):
        assert interval_to_seconds("hours", 0) == 0


class TestParseIntervalSetting:
    """Parse the combined interval setting into (type, value)."""

    def test_default(self):
        itype, value = parse_interval_setting("hours", 6)
        assert itype == "hours"
        assert value == 6

    def test_days(self):
        itype, value = parse_interval_setting("days", 1)
        assert itype == "days"
        assert value == 1

    def test_invalid_type_defaults_to_hours(self):
        itype, value = parse_interval_setting("bogus", 6)
        assert itype == "hours"
        assert value == 6


class TestIsScrapeDue:
    """Determine if a scrape is due based on last_scrape and interval."""

    def test_first_start_no_last_scrape(self):
        """Empty last_scrape means scrape is due (first start)."""
        due, reason = is_scrape_due("", "hours", 6)
        assert due is True
        assert "first" in reason.lower()

    def test_overdue(self):
        """Last scrape was longer ago than the interval → due."""
        past = time.time() - (7 * 3600)
        due, reason = is_scrape_due(str(past), "hours", 6)
        assert due is True
        assert "overdue" in reason.lower()

    def test_not_overdue(self):
        """Last scrape was within the interval → not due."""
        past = time.time() - (3 * 3600)
        due, reason = is_scrape_due(str(past), "hours", 6)
        assert due is False
        assert "not" in reason.lower()

    def test_exactly_at_interval(self):
        """Last scrape was exactly interval ago → due."""
        past = time.time() - (6 * 3600)
        due, _reason = is_scrape_due(str(past), "hours", 6)
        assert due is True

    def test_zero_interval_always_due(self):
        """Interval of 0 means always scrape."""
        due, _reason = is_scrape_due(str(time.time()), "hours", 0)
        assert due is True

    def test_invalid_last_scrape_treated_as_first_start(self):
        """Unparseable last_scrape → treat as first start (scrape)."""
        due, _reason = is_scrape_due("not-a-timestamp", "hours", 6)
        assert due is True

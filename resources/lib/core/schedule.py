"""
Pure scheduling logic for BDIX scraping intervals.

Kodi-independent so it is unit-testable without a Kodi environment.
"""

import time

# Approximate seconds per month (30 days)
_SECONDS_PER_MONTH = 30 * 24 * 3600

_INTERVAL_MAP = {
    "hours": 3600,
    "days": 86400,
    "weeks": 604800,
    "months": _SECONDS_PER_MONTH,
}


def interval_to_seconds(interval_type, interval_value):
    """
    Convert an interval type + value to total seconds.

    Args:
        interval_type: one of 'hours', 'days', 'weeks', 'months'
        interval_value: integer count

    Returns:
        total seconds (int)
    """
    multiplier = _INTERVAL_MAP.get(interval_type, 3600)
    try:
        value = int(interval_value)
    except (TypeError, ValueError):
        value = 0
    return multiplier * value


def parse_interval_setting(interval_type, interval_value):
    """
    Validate and normalize the interval setting.

    Returns:
        (interval_type, interval_value) as (str, int)
    """
    if interval_type not in _INTERVAL_MAP:
        interval_type = "hours"
    try:
        value = int(interval_value)
    except (TypeError, ValueError):
        value = 6
    value = max(value, 0)
    return interval_type, value


def is_scrape_due(last_scrape_str, interval_type, interval_value):
    """
    Determine if a scrape is due.

    Args:
        last_scrape_str: ISO timestamp string of last scrape, or empty/None
        interval_type: one of 'hours', 'days', 'weeks', 'months'
        interval_value: integer count

    Returns:
        (due: bool, reason: str)
    """
    interval_type, interval_value = parse_interval_setting(
        interval_type, interval_value
    )
    interval_seconds = interval_to_seconds(interval_type, interval_value)

    # Zero interval = always scrape
    if interval_seconds <= 0:
        return True, "interval zero (always scrape)"

    # No last scrape = first start → due
    if not last_scrape_str:
        return True, "first start (no previous scrape)"

    # Parse last scrape timestamp
    try:
        last_scrape = float(last_scrape_str)
    except (TypeError, ValueError):
        return True, "invalid last scrape timestamp (treat as first start)"

    now = time.time()
    elapsed = now - last_scrape

    if elapsed >= interval_seconds:
        return (
            True,
            f"overdue (elapsed {int(elapsed)}s >= interval {interval_seconds}s)",
        )

    return False, f"not due (elapsed {int(elapsed)}s < interval {interval_seconds}s)"

"""
Path helpers for BDIX scraping.
"""


def _extract_path_year(path):
    """
    Extract a 4-digit year from a path like '(1995)/movie.mkv' or '(1960-1994)/'.

    Returns the year as int, or None.
    """
    import re

    match = re.search(r"\((\d{4})", path)
    if match:
        return int(match.group(1))
    return None

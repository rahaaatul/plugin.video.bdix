"""
BDIX core — pure, Kodi-free logic.

Subpackages:
    core.http     — HttpClient (stdlib urllib wrapper)
    core.matcher  — match_filename: extract (title, year, confidence) from filenames
    core.library  — select_source, movie_to_item (ListItem property builders)
    core.schedule — interval_to_seconds, parse_interval_setting, is_scrape_due
    core.settings — get_setting*, pseudo_id, get_servers
    core.extract  — _extract_path_year
    core.servers  — MOVIE_SERVERS single source of truth for server URL lists
"""

__all__: list[str] = []

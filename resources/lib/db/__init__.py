"""
BDIX db — persistence layer.

Subpackages:
    db.base    — _BaseDB, QUALITY_RANK (shared SQLite helpers)
    db.media   — MediaDatabase (movies + TV shows)
    db.shows   — ShowDatabase
    db.manager — DatabaseManager (per-year multi-DB coordinator)
"""

__all__: list[str] = []

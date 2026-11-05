"""
BDIX db.base — shared SQLite base class and quality rank constants.

Extracted from resources/lib/database.py as part of the file/folder
reorganisation. No logic changes — pure structural split.
"""

import sqlite3
import xbmc
from pathlib import Path

from resources.lib.core.telemetry import log

# Quality rank: higher number = better quality.  Unknown qualities sort last.
QUALITY_RANK = {
    "2160p": 4,
    "1080p": 3,
    "720p": 2,
    "480p": 1,
    "sd": 0,
}


class _BaseDB:
    """Base class for MovieDatabase and ShowDatabase."""

    def __init__(self, path):
        self.path = path
        if path != ":memory:":
            parent = str(Path(path).parent)
            if parent:
                Path(parent).mkdir(parents=True, exist_ok=True)
        try:
            self.connection = sqlite3.connect(path, check_same_thread=False, timeout=30)
            # Enable WAL mode for concurrent read/write access
            self.connection.execute("PRAGMA journal_mode=WAL")
            self.connection.execute("PRAGMA busy_timeout=30000")
        except sqlite3.OperationalError as exc:
            log(
                f"BDIX DB: unable to open {path}, falling back to in-memory: {exc}",
                xbmc.LOGWARNING,
            )
            self.path = ":memory:"
            self.connection = sqlite3.connect(":memory:", timeout=30)
        self.connection.row_factory = sqlite3.Row
        self._create_schema()

    def close(self):
        self.connection.close()

    def _create_schema(self):
        raise NotImplementedError("subclass must implement _create_schema")

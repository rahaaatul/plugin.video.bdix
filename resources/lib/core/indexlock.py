"""Cross-process indexing lock and abort coordination.

Kodi runs the service and every plugin action as separate threads (and, on
some builds, separate processes) that all import ``resources.lib.*`` from the
same interpreter/module cache. A module-level ``threading`` primitive is not
reliable across processes, so coordination uses atomic files under the addon
temp dir:

* ``index.lock``  — created with ``O_CREAT | O_EXCL`` so exactly one indexing
  run can hold it at a time. Contains the owning pid and mtime for staleness.
* ``index.stop``  — created to request the active run abort; the pipeline
  polls :func:`stop_requested` between items/servers, so the run stops at the
  next checkpoint (near-immediate).

All entry points (service cycle, plugin background index, manual index) call
:func:`try_acquire` first and :func:`release` when done, so no two ever run
concurrently. :func:`request_stop` is what the Force Stop action invokes.
"""

import os
import time
import xbmc
import xbmcvfs
from pathlib import Path

from resources.lib.core.telemetry import log

LOCK_NAME = "index.lock"
STOP_NAME = "index.stop"

# A lock older than this is considered abandoned (e.g. Kodi crashed mid-run)
# and may be reclaimed. A full index of all servers can take a long time, so
# this is deliberately generous.
STALE_SECONDS = 6 * 60 * 60


def _dir():
    return str(Path(xbmcvfs.translatePath("special://temp/plugin.video.bdix")))


def _lock_path():
    return os.path.join(_dir(), LOCK_NAME)


def _stop_path():
    return os.path.join(_dir(), STOP_NAME)


def _clear_stale_lock():
    """Remove a lock file that is too old to be a live run."""
    path = _lock_path()
    try:
        age = time.time() - os.path.getmtime(path)
    except OSError:
        return
    if age > STALE_SECONDS:
        log(f"BDIX indexlock: reclaiming stale lock (age={int(age)}s)")
        try:
            os.remove(path)
        except OSError:
            pass


def try_acquire():
    """Attempt to acquire the indexing lock without blocking.

    Returns True if this caller now owns the single indexing slot. Clears any
    leftover stop flag from a previous run so a fresh run is not aborted.
    """
    try:
        Path(_dir()).mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log(f"BDIX indexlock: mkdir failed: {exc}", xbmc.LOGWARNING)

    # Clear a stale stop request from a prior, already-finished run.
    _clear_stop()

    _clear_stale_lock()

    try:
        fd = os.open(_lock_path(), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    except OSError as exc:
        log(f"BDIX indexlock: acquire failed: {exc}", xbmc.LOGWARNING)
        return False

    try:
        os.write(fd, str(os.getpid()).encode())
    finally:
        os.close(fd)
    return True


def release():
    """Release the indexing lock so another run may start."""
    try:
        os.remove(_lock_path())
    except OSError:
        pass


def is_locked():
    """Return True if a lock file currently exists (a run may be active)."""
    return Path(_lock_path()).exists()


def request_stop():
    """Request the active indexing run to abort at its next checkpoint."""
    try:
        Path(_dir()).mkdir(parents=True, exist_ok=True)
        with open(_stop_path(), "w") as handle:
            handle.write("1")
    except OSError as exc:
        log(f"BDIX indexlock: request_stop failed: {exc}", xbmc.LOGWARNING)


def _clear_stop():
    try:
        os.remove(_stop_path())
    except OSError:
        pass


def stop_requested():
    """Return True if a stop has been requested (used as pipeline abort cb)."""
    return Path(_stop_path()).exists()
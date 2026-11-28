# BDIX Add-on — Developer Guide

**Add-on ID:** `plugin.video.bdix`
**Name:** BDIX Media Indexer
**Version:** 1.0.1
**Platform:** Kodi Omega (Kodi 21.x)
**License:** GPL-2.0-or-later

BDIX indexes BDIX h5ai file servers into a local SQLite library so users can browse and stream movies and TV shows from Kodi. It integrates with [TMDb Helper](https://github.com/martijnka/nchas) for metadata matching and playback routing.

This guide is written for both **human developers** and **AI coding agents**. It covers architecture, codebase tour, conventions, build/test commands, feature-add workflows, examples, and troubleshooting.

---

## Table of Contents

1. [Quick-Start Checklist](#quick-start-checklist)
2. [Overview & Use Cases](#overview--use-cases)
3. [Installation & Development Environment Setup](#installation--development-environment-setup)
4. [Core Architecture & Component Interactions](#core-architecture--component-interactions)
5. [Codebase Tour — Key Files & Modules](#codebase-tour--key-files--modules)
6. [Coding Conventions](#coding-conventions)
7. [Build & Test Commands](#build--test-commands)
8. [Adding New Features — Step-by-Step](#adding-new-features---step-by-step)
9. [Common Tasks — Code Examples](#common-tasks---code-examples)
10. [Troubleshooting — Frequent Development Issues](#troubleshooting---frequent-development-issues)
11. [Glossary](#glossary)

---

## Quick-Start Checklist

| # | Task | Command / Step | Verified By |
|---|------|----------------|-------------|
| 1 | Clone / locate the addon | Working copy at `plugin.video.bdix/` | `ls plugin.video.bdix/` |
| 2 | Install Python deps | `pip install pytest ruff` (dev only) | `pytest --version` |
| 3 | Run the test suite | `python -m pytest tests/` | All tests green |
| 4 | Lint the code | `ruff check addon.py service.py resources/lib/ tests/` | No findings |
| 5 | Install in Kodi | Zip the folder → Install from zip in Kodi | Add-on appears in Video Add-ons |
| 6 | Configure servers | Settings → BDIX Servers → Base URLs | Valid h5ai URLs saved |
| 7 | Run first index | Select "[Reindex now]" from add-on root | Notification shows indexed counts |

---

## Overview & Use Cases

### What BDIX Does

BDIX is a **Kodi video add-on** (`xbmc.python.pluginsource`) plus a **background service** (`xbmc.service`). It:

1. **Crawls** configured h5ai file servers (year-by-year, latest first) using Python's built-in `html.parser`.
2. **Matches** video filenames to TMDB IDs (title + year extraction).
3. **Enriches** with TMDB/TVDB metadata (posters, ratings, genres, cast, artwork).
4. **Stores** everything in per-year SQLite databases under `special://temp/plugin.video.bdix/`.
5. **Exposes** a browsable library (movies, TV shows, seasons, episodes) through Kodi's video add-on interface.
6. **Resolves** playback by selecting a source URL (auto highest/lowest quality or ask-the-user).
7. **Re-indexes** on a configurable schedule via the background service, or manually via "[Reindex now]".
8. **Heals** broken source URLs via the "Doctor" tool (`Runscript(plugin.video.bdix,action=doctor)`).

### Use Cases

| Persona | What they do | BDIX flow |
|---------|--------------|-----------|
| End user | Browse local BDIX movies | Add-on root → browse → pick movie → play |
| End user | Browse TV shows & episodes | Add-on root → browse TV → show → season → episode → play |
| End user | Refresh library after new uploads | "[Reindex now]" or wait for auto-scrape |
| End user | Fix playback after file renames | "Doctor" tool heals broken URLs |
| Integrator | Launch playback from TMDb Helper | `Runscript(plugin.video.themoviedb.helper,play=movie,tmdb_id=...)` routes to BDIX `action=play` |
| Developer | Add a new scrape target | Register server URL in settings → scraper picks it up automatically |
| Developer | Add a new browse action | Add `action=` branch in `addon.py:main()` + handler function |

---

## Installation & Development Environment Setup

### Runtime Installation (Kodi)

1. **Build the add-on zip** from the `plugin.video.bdix/` folder (everything except `__pycache__`, `.pytest_cache`, `.ruff_cache`).
2. In Kodi: **Settings → Add-ons → Install from zip file** → select the zip.
3. The add-on appears under **Video Add-ons**.
4. Open **BDIX → Settings** and configure:
   - **Base URLs** (comma-separated h5ai movie server URLs)
   - **TV base URLs** (comma-separated h5ai TV server URLs)
   - **Indexing** options (schedule, limit, request delay)
   - **Playback** source-selection mode

### Development Environment (Outside Kodi)

BDIX has **no third-party runtime dependencies** — it uses only the Python standard library plus Kodi's `xbmc*` modules at runtime. For off-Kodi development and testing:

**Prerequisites:**
- Python 3.10+ (the add-on targets Kodi Omega's embedded Python 3)
- `pytest` for running the test suite
- `ruff` for linting (optional but used by the project)
- `pyrefly` for static type checking (optional but used by the project)

**Type stubs:** Root-level `.pyi` stub files (`xbmc.pyi`, `xbmcaddon.pyi`, `xbmcgui.pyi`, `xbmcplugin.pyi`, `xbmcvfs.pyi`, `pytest.pyi`) declare the Kodi/pytest API surface used by the add-on, so type checking works outside Kodi where these modules aren't installed.

```bash
# Install dev tooling
pip install pytest ruff pyrefly

# Run the full test suite
python -m pytest tests/

# Run a single test file
python -m pytest tests/core/test_matcher.py -v

# Lint everything
ruff check addon.py service.py resources/lib/ tests/

# Lint + format check
ruff check --fix addon.py service.py resources/lib/ tests/

# Type check
pyrefly check addon.py service.py resources/lib/ tests/
```

**Running tests outside Kodi:**

Test files mock `xbmc`, `xbmcgui`, `xbmcplugin`, `xbmcaddon`, `xbmcvfs` before importing the module under test. Each test file inserts `resources/lib/` onto `sys.path` so subpackage imports like `from resources.lib.core.matcher import match_filename` work. See `tests/conftest.py` for the canonical mocking pattern.

**Note:** `addon.py` and `service.py` import the real `xbmc*` modules, so they can only be executed inside Kodi. Pure logic (URL parsing, settings helpers, matcher, library helpers, service scheduling) is tested outside Kodi via mocks.

---

## Core Architecture & Component Interactions

### High-Level Data Flow

```
┌─────────────────────────────────────────────────────────────────┐
│                     Kodi UI / User                              │
│  (Video Add-ons → BDIX → browse / play / index / doctor)       │
└──────────────────┬──────────────────────────────────────────────┘
                   │ plugin://plugin.video.bdix/?action=...
                   ▼
┌─────────────────────────────────────────────────────────────────┐
│  addon.py  — main() URL dispatcher                              │
│  Routes action= to browse/play/index/doctor/browse_tv/...       │
└──────────────────┬──────────────────────────────────────────────┘
                   │
        ┌────────┴────────┐
        ▼                 ▼
┌─────────────┐   ┌──────────────────┐
│  browse*    │   │  play / play_ep  │
│  (DB read)  │   │  (DB read → URL) │
└──────┬──────┘   └────────┬─────────┘
       │                   │
       ▼                   ▼
┌─────────────────────────────────────────────────────────────────┐
│  resources/lib/db/manager.py — DatabaseManager                    │
│  Per-year SQLite: movies/{year}.db, shows/{year}.db             │
└─────────────────────────────────────────────────────────────────┘
        ▲                   ▲
        │                   │
┌───────┴───────┐   ┌───────┴───────┐
│   scraper     │   │   metadata    │
│   (H5aiScraper│   │  TMDB/TVDB    │
│    + service) │   │   clients     │
└───────┬───────┘   └───────┬───────┘
        │                   │
        ▼                   ▼
┌─────────────────────────────────────────────────────────────────┐
│  HTTP layer — resources/lib/core/http.py (HttpClient, urllib-based) │
│  External h5ai servers ←→ TMDB/TVDB APIs                        │
└─────────────────────────────────────────────────────────────────┘
```

### Component Responsibilities

| Module | Responsibility | Kodi dependency? | Unit-testable outside Kodi? |
|--------|---------------|------------------|-----------------------------|
| `addon.py` | Kodi plugin entry point; URL dispatch; browse/play/index handlers; progress dialogs | Yes (`xbmc*`) | Partial (pure helpers mocked) |
| `service.py` (root) | Background service Monitor loop; triggers scheduled indexing | Yes (`xbmc.Monitor`) | No (needs Kodi) |
| `resources/lib/core/schedule.py` | Pure scheduling logic: `interval_to_seconds`, `is_scrape_due`, `parse_interval_setting` | No | Yes |
| `resources/lib/scrape/service_cycle.py` | `run_indexing_cycle` — single scrape cycle execution | No | Yes |
| `resources/lib/scrape/scraper.py` | `H5aiScraper` — crawls h5ai HTML fallback tables; yields video/episode items | No (uses `xbmc.log` only) | Yes (fake HTTP client) |
| `resources/lib/db/manager.py` | `DatabaseManager`, `MovieDatabase`, `ShowDatabase` — per-year SQLite stores | No (uses `xbmc.log`, `xbmcvfs`) | Yes (in-memory SQLite) |
| `resources/lib/core/http.py` | `HttpClient` — urllib wrapper with rate limiting | No | Yes |
| `resources/lib/metadata/unified.py` | `MetadataClient` (TMDB primary, TVDB fallback) + `lookup_*` helpers | No (uses `xbmc.log`) | Yes (mock HTTP) |
| `resources/lib/core/matcher.py` | `match_filename` — extracts (title, year, confidence) from filenames | No | Yes |
| `resources/lib/core/library.py` | `select_source`, `movie_to_item`, `_parse_artwork` — pure Kodi ListItem helpers | No | Yes |
| `resources/lib/doctor.py` | `Doctor` — heals broken source URLs via similarity matching | Yes (`xbmc*`, `xbmcgui`) | Partial |
| `resources/settings.xml` | Kodi settings UI (servers, indexing, playback) | Yes (Kodi settings) | N/A |
| `addon.xml` | Add-on manifest; declares extensions and metadata | Yes (Kodi reads it) | N/A |

### Threading Model

- **Indexing** (`index`, `index_tv`, `index_all`, service cycle) runs on a **daemon background thread** so Kodi's progress dialog stays responsive and the user can cancel.
- The main thread polls `thread.is_alive()` every 200 ms, updating the dialog and checking `dialog.iscanceled()` → sets an `abort` flag checked by the scraper loop.
- **Service loop** (`service.py` root) uses `xbmc.Monitor.waitForAbort()` to sleep between scraping cycles, waking immediately on Kodi shutdown.

### Database Layout

```
special://temp/plugin.video.bdix/
├── movies/
│   ├── 2026.db
│   ├── 2025.db
│   └── ...
└── shows/
    ├── 2026.db
    ├── 2025.db
    └── ...
```

- Each **year** gets its own SQLite file. Movies and TV never reference each other, so corruption in one year's DB doesn't affect others.
- `movies` table: one row per TMDB id (or pseudo-id for unmatched items), with full TMDB metadata (including `writers`, `directors`, `cast`, `ratings`).
- `sources` table: one row per playable URL, ranked by quality (`rank` column: 2160p=4 … sd=0).
- `scanned_folders` table: tracks folder path + file count for incremental rescans.
- `shows` table: one row per show (including `writers`, `cast`, `ratings`); `seasons` table stores per-season title/overview/poster; `episodes` table stores per-episode metadata including `cast` and `writers`.

---

## Codebase Tour — Key Files & Modules

### Entry Points

| File | Role |
|------|------|
| `addon.xml` | Add-on manifest. Declares `xbmc.python.pluginsource` → `addon.py` and `xbmc.service` → `service.py`. Settings, summary, license, website. |
| `addon.py` | Main plugin. `main()` parses `sys.argv` (handle, base URL, query string) and dispatches on `action`. |
| `service.py` (root) | Background service. `xbmc.Monitor` loop; runs `_run_indexing_cycle()` on schedule. |

### `addon.py` — Actions & Handlers

`main()` reads `args.get("action", "browse")` and routes:

| Action | Handler | Purpose |
|--------|---------|---------|
| `(default)` | `maybe_index_on_start()` → `browse()` | Auto-index if due, then list movies |
| `browse` | `browse()` | List all movies from DB as ListItems |
| `play` | `play(tmdb_id)` | Resolve movie by TMDB id → direct URL |
| `play_episode` | `play_episode(show_tmdb_id, season, episode)` | Resolve TV episode → direct URL |
| `index` | `index()` | Manual movie re-index with progress dialog |
| `index_tv` | `index_tv()` | Manual TV re-index with progress dialog |
| `index_all` | `index_all()` | Parallel movie + TV indexing |
| `doctor` | `run_doctor()` (from `resources/lib/doctor.py`) | Heal broken URLs |
| `browse_tv` | `browse_tvshows()` | List all TV shows |
| `browse_seasons` | `browse_seasons(show_tmdb_id)` | List seasons of a show |
| `browse_episodes` | `browse_episodes(show_tmdb_id, season)` | List episodes of a season |

#### Shared helpers in `addon.py`

Two helpers were extracted to eliminate duplication across the indexing and artwork-rendering code:

**`_parse_artwork(item)`** (line ~106)
Parses artwork from a database record dict and returns a dict of Kodi art keys (`poster`, `thumb`, `fanart`, `landscape`, `clearlogo`, `keyart`, `set.poster`, `set.fanart`, `set.landscape`, `set.keyart`). Used by `browse()` and `browse_tvshows()`. Note: `browse_episodes()` and `play_episode()` still build artwork inline and have not yet been migrated to this helper.

**`_run_indexing_with_progress(dialog_title, thread_target, stats_defaults, notification_msg=None, on_complete=None)`** (line ~142)
Runs an indexing scrape on a background thread with a cancelable Kodi progress dialog. Parameters:

- `dialog_title`: title shown in the progress dialog
- `thread_target(abort_cb, progress, result)`: performs scraping; stores stats in `result["stats"]`, updates `progress["percent"]` via its own `progress_cb` closure
- `stats_defaults`: default stats dict used when the thread yields none
- `notification_msg`: format string for the completion notification (e.g. `"Indexing complete: %d movies, %d sources"`)
- `on_complete`: callable(stats) invoked after completion (e.g. `lambda stats: browse(addon_handle, base_url)`)

All four indexing actions (`index`, `index_tv`, `index_all`, `_run_startup_index`) now delegate to this helper instead of duplicating the thread/dialog boilerplate.

### `resources/lib/` — Library Subpackages

`resources/lib/` is organized into four domain subpackages:

| Subpackage | Modules | Purpose |
|------------|---------|---------|
| `core/` | `servers`, `http`, `matcher`, `library`, `schedule`, `settings`, `extract`, `score`, `telemetry` | Pure, Kodi-free logic: server URL lists, HTTP client, filename matching, library helpers, scheduling, settings, path/year extraction, score normalization, logging/notifications (telemetry) |
| `db/` | `base`, `movies`, `shows`, `manager` | Persistence layer: `_BaseDB` + `QUALITY_RANK`, `MovieDatabase`, `ShowDatabase`, `DatabaseManager` (per-year multi-DB coordinator) |
| `scrape/` | `universal_pipeline`, `service_cycle`, `providers/`, `providers/registry`, `providers/provider_loader` | Indexing pipelines: `run_universal_pipeline`, `run_indexing_cycle`, provider-based scraping (DhakaFlix, etc.) |
| `metadata/` | `base`, `tmdb`, `tvdb`, `anilist`, `unified`, `updater` | Metadata enrichment: `_BaseClient`, `TMDBClient`, `TVDBClient`, `AniListClient`, `MetadataClient` + `lookup_*` helpers, `update_movie_metadata`/`update_show_metadata` |

Each subpackage has its own `__init__.py` with docstring + `__all__`.

### Entry Points

| File | Role |
|------|------|
| `addon.xml` | Add-on manifest. Declares `xbmc.python.pluginsource` → `addon.py` and `xbmc.service` → `service.py`. Settings, summary, license, website. |
| `addon.py` | Main plugin. `main()` parses `sys.argv` (handle, base URL, query string) and dispatches on `action`. |
| `service.py` (root) | Background service. `xbmc.Monitor` loop; runs `run_indexing_cycle()` on schedule. |

### `addon.py` — Actions & Handlers

`main()` reads `args.get("action", "browse")` and routes:

| Action | Handler | Purpose |
|--------|---------|---------|
| `(default)` | `maybe_index_on_start()` → `browse()` | Auto-index if due, then list movies |
| `browse` | `browse()` | List all movies from DB as ListItems |
| `play` | `play(tmdb_id)` | Resolve movie by TMDB id → direct URL |
| `play_episode` | `play_episode(show_tmdb_id, season, episode)` | Resolve TV episode → direct URL |
| `index` | `index()` | Manual movie re-index with progress dialog |
| `index_tv` | `index_tv()` | Manual TV re-index with progress dialog |
| `index_all` | `index_all()` | Parallel movie + TV indexing |
| `doctor` | `run_doctor()` (from `resources/lib/doctor.py`) | Heal broken URLs |
| `browse_tv` | `browse_tvshows()` | List all TV shows |
| `browse_seasons` | `browse_seasons(show_tmdb_id)` | List seasons of a show |
| `browse_episodes` | `browse_episodes(show_tmdb_id, season)` | List episodes of a season |

#### Shared helpers in `addon.py`

Two helpers were extracted to eliminate duplication across the indexing and artwork-rendering code:

**`_parse_artwork(item)`** — moved to `resources/lib/core/library.py`
Parses artwork from a database record dict and returns a dict of Kodi art keys (`poster`, `thumb`, `fanart`, `landscape`, `clearlogo`, `keyart`, `set.poster`, `set.fanart`, `set.landscape`, `set.keyart`). Used by `browse()` and `browse_tvshows()`.

**`_run_indexing_with_progress(dialog_title, thread_target, stats_defaults, notification_msg=None, on_complete=None)`** (line ~142)
Runs an indexing scrape on a background thread with a cancelable Kodi progress dialog. Parameters:

- `dialog_title`: title shown in the progress dialog
- `thread_target(abort_cb, progress, result)`: performs scraping; stores stats in `result["stats"]`, updates `progress["percent"]` via its own `progress_cb` closure
- `stats_defaults`: default stats dict used when the thread yields none
- `notification_msg`: format string for the completion notification (e.g. `"Indexing complete: %d movies, %d sources"`)
- `on_complete`: callable(stats) invoked after completion (e.g. `lambda stats: browse(addon_handle, base_url)`)

All four indexing actions (`index`, `index_tv`, `index_all`, `_run_startup_index`) now delegate to this helper instead of duplicating the thread/dialog boilerplate.

### `resources/lib/` — Library Modules (by subpackage)

| Subpackage / Module | Key Classes / Functions |
|---------------------|------------------------|
| `core/servers.py` | `MOVIE_SERVERS` — single source of truth for movie server URL lists |
| `core/http.py` | `HttpClient(delay, user_agent)` — `get/head/post` returning `(ok, body, error)` (requests-backed) |
| `core/matcher.py` | `match_filename(filename, path_year=None)` → `(title, year, confidence)` |
| `core/library.py` | `select_source(sources, mode)`, `movie_to_item(movie)` (now with `writers`, `directors`), `_parse_artwork(item)` (now with `landscape`, `set.landscape`, `set.keyart`) |
| `core/schedule.py` | `interval_to_seconds(itype, value)`, `parse_interval_setting(itype, value)`, `is_scrape_due(last_scrape, itype, value)` |
| `core/settings.py` | `get_setting`, `get_setting_int`, `get_servers`, `pseudo_id`, `_get_addon` (cached `xbmcaddon.Addon` instance), `get_fanarttv_api_key` |
| `core/extract.py` | `_extract_path_year(path)` — extracts 4-digit year from folder path |
| `core/score.py` | Score normalization helpers |
| `core/telemetry.py` | `log`, `log_exception`, `notify_*`, `ProgressOverlay`, `_addon_name` (logging/notification helpers) |
| `db/base.py` | `_BaseDB`, `QUALITY_RANK` |
| `db/movies.py` | `MovieDatabase` — `upsert_movie` (now with `writers`, `directors`), `get_movie`, `list_movies`, `add_source`, `upsert_scanned_folder`, `get_scanned_folder` |
| `db/shows.py` | `ShowDatabase` — `upsert_tvshow` (now with `writers`, `cast`), `get_tvshow`, `list_tvshows`, `upsert_season` (title/overview/poster), `upsert_episode` (now with `cast`, `writers`), `get_episode` |
| `db/manager.py` | `DatabaseManager` — per-year multi-DB coordinator |
| `scrape/universal_pipeline.py` | `run_universal_pipeline()` — single scrape cycle for movies/TV |
| `scrape/service_cycle.py` | `run_indexing_cycle()` |
| `scrape/providers/` | Provider registry + DhakaFlix provider modules |
| `scrape/providers/registry.py` | Provider registry |
| `scrape/providers/provider_loader.py` | Provider loader |
| `metadata/base.py` | `_BaseClient` — rate-limited HTTP client |
| `metadata/tmdb.py` | `TMDBClient` (movie `writers`/`directors`, TV `writers`, trailers, `get_season_details`, `get_fanarttv_artwork`, `_merge_fanarttv`, episode `cast`) |
| `metadata/tvdb.py` | `TVDBClient` |
| `metadata/anilist.py` | `AniListClient` |
| `metadata/unified.py` | `MetadataClient` (TMDB primary, TVDB fallback; merges `writers`), `lookup_movie`, `lookup_tvshow`, `lookup_episode` |
| `metadata/updater.py` | `update_movie_metadata`, `update_show_metadata` (now `writers`, `directors`, `ratings`, `ep_cast`, `ep_writers`, `show_ratings`) |
| `doctor.py` | `Doctor`, `run_doctor()` |

### Tests

Located in `tests/` mirroring the subpackage structure:

| Test file | Covers |
|-----------|--------|
| `tests/core/test_matcher.py` | Filename → (title, year, confidence) extraction |
| `tests/core/test_score.py` | Score normalization |
| `tests/core/test_telemetry.py` | Telemetry logging/notifications |
| `tests/core/test_schedule.py` | Interval parsing, scrape-due logic |
| `tests/core/test_library.py` | `select_source` modes, `movie_to_item`, `_parse_artwork` |
| `tests/core/test_servers.py` | `MOVIE_SERVERS` single source of truth |
| `tests/core/test_settings.py` | `pseudo_id` |
| `tests/core/test_extract.py` | `_extract_path_year` |
| `tests/db/test_manager.py` | `DatabaseManager` cross-year aggregation |
| `tests/db/test_movies.py` | SQLite schema, upsert dedup, source ranking, composite `scanned_folders` key |
| `tests/db/test_shows.py` | TV show/season/episode CRUD |
| `tests/scrape/test_scraper.py` | h5ai HTML parsing, recursion, quality inference |
| `tests/scrape/test_providers.py` | Provider registry/loader |
| `tests/scrape/test_universal_pipeline.py` | Universal pipeline |
| `tests/scrape/test_service_cycle.py` | Service cycle |
| `tests/metadata/test_unified.py` | `MetadataClient` + `lookup_*` helpers |
| `tests/metadata/test_anilist.py` | AniList client |
| `tests/metadata/test_updater.py` | `update_movie_metadata` / `update_show_metadata` |
| `tests/test_doctor.py` | `Doctor` similarity + normalization |

Each file is a standalone pytest module with Kodi mocks at the top.

---

## Coding Conventions

### Language & Style

- **Python 3**, targeting Kodi Omega's embedded interpreter (Python 3.x).
- Runtime code may use `requests` (`script.module.requests` in Kodi) in addition to the standard library; import it defensively with `try/except ImportError` since it is unavailable outside Kodi. No `beautifulsoup` or other third-party packages.
- **Docstrings** on all public functions and classes (one-line summary + Args/Returns sections where non-trivial).
- **Logging** via `resources.lib.core.logger.log(msg, level=...)` (wraps `xbmc.log`). Default level `LOGINFO` (when no level is passed). Only `LOGDEBUG` is gated by the addon `debug` setting / Kodi global debug; `LOGINFO`+ always emit. Prefix with `"BDIX:"` or `"BDIX <component>:"`. Use `xbmc.LOGFATAL` for unrecoverable. Avoid `LOGNOTICE`/`LOGSEVERE` (removed in v19).
- **Error handling**: defensive `try/except` around network and DB calls; log and continue rather than crash. Per-server exceptions are captured in `stats["errors"]` and do not abort the whole scrape.
- **Type hints**: used sparingly (see `http_client.py` for `Optional`/`annotations`). Not required everywhere.

### Naming

- Functions: `snake_case`
- Classes: `PascalCase`
- Modules: `snake_case`
- Constants: `UPPER_SNAKE` (e.g. `QUALITY_RANK`, `VIDEO_EXTENSIONS`, `_INTERVAL_MAP`)
- Private module-level names: leading underscore (e.g. `_YEAR_RE`, `_crawl_year`)
- Kodi add-on handle param: `addon_handle`; base URL param: `base_url`

### Settings

Read settings via helpers in `resources/lib/core/settings.py` (never call `ADDON.getSetting` directly in library code):

```python
from resources.lib.core.settings import get_setting, get_setting_int, get_servers

value = get_setting(ADDON, "key", default)
```

### Server URLs

Movie server URLs live in `resources/lib/core/servers.py` as `MOVIE_SERVERS` — the single source of truth. `addon.py` imports from there rather than defining its own list:

```python
from resources.lib.core.servers import MOVIE_SERVERS
```

### Tests

- Framework: **pytest**
- Style: TDD — one `test_<module>.py` per library module, mirroring the subpackage under `tests/`.
- Mock Kodi modules at the top of each test file (see `tests/conftest.py` for the canonical pattern).
- Use real in-memory SQLite for DB tests (`MovieDatabase(":memory:")`).
- Use fake HTTP clients with canned HTML for scraper tests (see `tests/scrape/test_scraper.py` `FakeHttpClient`).
- Test files add `resources/lib/` to `sys.path` and import via subpackage paths (e.g. `from resources.lib.core.matcher import match_filename`).

### Git / Commits

Not enforced by tooling, but prefer descriptive messages. Example: `feat(scraper): support 4k quality inference from folder name`.

---

## Build & Test Commands

There is no formal build step (no `setup.py`, `pyproject.toml`, or `requirements.txt`). The add-on is a directory of Python files consumed directly by Kodi.

### Lint

```bash
# Lint all Python files
ruff check addon.py service.py resources/lib/ tests/

# Auto-fix safe issues
ruff check --fix addon.py service.py resources/lib/ tests/
```

### Test

```bash
# Full suite
python -m pytest tests/

# Single file, verbose
python -m pytest tests/core/test_matcher.py -v

# Stop on first failure
python -m pytest tests/ -x
```

### Type check

```bash
pyrefly check addon.py service.py resources/lib/ tests/
```

### Package for Kodi

```bash
# From the BDIX repo root
zip -r plugin.video.bdix.zip plugin.video.bdix/ -x "*/__pycache__/*" "*/.pytest_cache/*" "*/.ruff_cache/*" "pyproject.toml"
```

Install the resulting `plugin.video.bdix.zip` in Kodi via Settings → Add-ons → Install from zip file.

---

## Adding New Features — Step-by-Step

This section walks through the two most common feature types: **a new browse/action** and **a new metadata source**. It also covers the general principle of where to register hooks.

### Principle: Keep Kodi Code Thin, Logic Pure

- **Kodi-facing code** (`addon.py`, root `service.py`, `doctor.py`): minimal. Handles `xbmcgui` dialogs, `xbmcplugin` directory items, `xbmc.Monitor` loop.
- **Pure logic** (matcher, library, service scheduling, database, scraper, http, metadata): no `xbmc` imports where possible, so it can be unit-tested outside Kodi.

When adding a feature, put as much as possible in the pure library layer, then expose it through a thin `addon.py` handler.

---

### Scenario A: Add a New Browse Action (e.g. `action=genre`)

**Step 1 — Add the handler in `addon.py`:**

```python
def browse_by_genre(addon_handle, base_url, genre):
    """List movies from the local database filtered by genre."""
    db_manager = get_database()
    try:
        movies = db_manager.list_movies()
    finally:
        db_manager.close_all()

    filtered = [m for m in movies if genre.lower() in (m.get("genres") or "").lower()]

    xbmcplugin.setContent(addon_handle, "movies")
    xbmcplugin.addSortMethod(addon_handle, xbmcplugin.SORT_METHOD_TITLE)

    for movie in filtered:
        item = movie_to_item(movie)
        # ... build ListItem as in browse() ...
        play_url = build_url(base_url, action="play", tmdb_id=str(item["tmdb_id"]))
        xbmcplugin.addDirectoryItem(
            handle=addon_handle, url=play_url, listitem=listitem, isFolder=False
        )

    xbmcplugin.endOfDirectory(addon_handle, succeeded=True)
```

**Step 2 — Register the dispatch branch in `main()`:**

```python
elif action == "genre":
    genre = args.get("genre")
    if genre:
        browse_by_genre(addon_handle, base_url, genre)
    else:
        xbmcplugin.endOfDirectory(addon_handle, succeeded=True)
```

**Step 3 — Generate a link to it (from `browse()` or elsewhere):**

```python
genre_url = build_url(base_url, action="genre", genre="Action")
```

**Step 4 — Add a test** in `tests/test_addon_pure.py` (or a new test file under `tests/core/` or `tests/scrape/`) covering `build_url` with the new action, and any pure helper you added.

---

### Scenario B: Add a New Metadata Source (e.g. a third API)

**Step 1 — Implement the client in `resources/lib/metadata/unified.py`:**

Follow the `TMDBClient` / `TVDBClient` pattern in `resources/lib/metadata/tmdb.py` and `resources/lib/metadata/tvdb.py`. Subclass `_BaseClient` or implement the same method signatures:

```python
class NewApiClient(_BaseClient):
    def __init__(self, api_key, language="en"):
        super().__init__("https://api.example.com", api_key, language)

    def search_movie(self, title, year=None):
        # returns {"id": ..., "title": ..., "year": ...} or None
        ...

    def get_movie_details(self, tmdb_id):
        # returns the full details dict (same shape as TMDBClient.get_movie_details)
        ...
```

**Step 2 — Wire it into `MetadataClient` (optional):**

If you want fallback behavior, add it to `MetadataClient`:

```python
class MetadataClient(object):
    def __init__(self, language="en", search_language=""):
        self.tmdb = TMDBClient(language, search_language)
        self.tvdb = TVDBClient(language, search_language)
        self.newapi = NewApiClient(api_key, language)

    def search_movie(self, title, year=None):
        result = self.tmdb.search_movie(title, year)
        if result:
            return result
        result = self.tvdb.search_tvshow(title, year)
        if result:
            return result
        return self.newapi.search_movie(title, year)
```

**Step 3 — Update tests:**

Add `tests/metadata/test_metadata.py` with a fake HTTP client returning canned JSON. Mock `resources.lib.metadata` in `addon.py` tests if needed.

---

### Scenario C: Add a New Setting

**Step 1 — Add to `resources/settings.xml`:**

```xml
<setting id="my_new_setting" type="bool" label="My new feature"
         default="false" />
```

**Step 2 — Read it in code:**

```python
from resources.lib.settings import get_setting

value = get_setting(ADDON, "my_new_setting", "false")
```

**Step 3 — Document it** in this guide (or a settings comment).

---

### Hook / Extension Points Summary

| Extension point | Where to hook | Mechanism |
|-----------------|---------------|-----------|
| New browse/list action | `addon.py:main()` | `elif action == "myaction":` branch + handler function |
| New playback action | `addon.py:main()` | `action="play"`-style branch; resolve URL via `xbmcplugin.setResolvedUrl` |
| New server target | `resources/settings.xml` | Add URL to `base_urls` / `tv_base_urls`; scraper iterates the list automatically |
| New scrape pipeline | `resources/lib/scrape/` | New pipeline module; call from `addon.py` action handler |
| New metadata provider | `resources/lib/metadata/` | New client class; optionally compose into `MetadataClient` |
| New DB table/schema | `resources/lib/db/` | Add `CREATE TABLE` in `_create_schema()` + CRUD methods |
| New quality rank | `resources/lib/db/base.py` | Add to `QUALITY_RANK` dict |
| Doctor heal rule | `resources/lib/doctor.py` | Extend `_find_replacement()` or `_similarity()` |
| New setting | `resources/settings.xml` + `resources/lib/core/settings.py` | Add `<setting id="...">` + read via `get_setting` |

---

## Common Tasks — Code Examples

### Example 1: Parse a plugin URL query string

```python
from addon import parse_args, build_url

args = parse_args("?action=play&tmdb_id=550&source=auto_highest")
# {'action': 'play', 'tmdb_id': '550', 'source': 'auto_highest'}

url = build_url("plugin://plugin.video.bdix/", action="play", tmdb_id="550")
# 'plugin://plugin.video.bdix/?action=play&tmdb_id=550'
```

### Example 2: Match a filename to (title, year, confidence)

```python
from resources.lib.core.matcher import match_filename

title, year, conf = match_filename("12.Angry.Men.1957.720p.BluRay.x264.mkv")
# title='12 Angry Men', year=1957, conf=0.9

# With a year hint from the folder path (used when filename has no year)
title, year, conf = match_filename("Some Movie.mkv", path_year=1995)
# title='Some Movie', year=1995, conf=0.6
```

### Example 3: Select a playable source by mode

```python
from resources.lib.core.library import select_source

sources = [
    {"url": "http://a/720p.mkv", "quality": "720p", "rank": 2},
    {"url": "http://b/1080p.mkv", "quality": "1080p", "rank": 3},
]
url, source = select_source(sources, "auto_highest")
# url='http://b/1080p.mkv', source is the 1080p dict

url, sources = select_source(sources, "ask")
# url=None; caller shows a dialog with all sources
```

### Example 4: Read server URLs from settings

```python
from resources.lib.core.servers import MOVIE_SERVERS

# MOVIE_SERVERS is the single source of truth for movie server URL lists
```

### Example 5: Run a scrape programmatically (outside Kodi, with mocks)

```python
from resources.lib.core.http import HttpClient
from resources.lib.db.manager import DatabaseManager
from resources.lib.scrape.scraper import H5aiScraper
from resources.lib.scrape.movie_pipeline import run_scrape
from resources.lib.core.matcher import match_filename

http = HttpClient(delay=0)
db = DatabaseManager(":memory:")
stats = run_scrape(
    http_client=http,
    db_manager=db,
    servers=["http://example-h5ai-server/movies/"],
    matcher=match_filename,
    limit=0,
)
print(stats)  # {'servers_scraped': 1, 'videos_found': N, 'movies_stored': N, ...}
db.close_all()
```

### Example 6: Check if a scrape is due (pure logic, no Kodi)

```python
from resources.lib.core.schedule import is_scrape_due

due, reason = is_scrape_due("", "hours", 6)
# (True, 'first start (no previous scrape)')

due, reason = is_scrape_due(str(time.time() - 7 * 3600), "hours", 6)
# (True, 'overdue ...')
```

### Example 7: Add a source URL to the database

```python
from resources.lib.db.manager import DatabaseManager

db = DatabaseManager(":memory:")
db.upsert_movie(tmdb_id=550, title="Fight Club", year=1999)
db.add_source(
    tmdb_id=550,
    server="172.16.50.7",
    path="/DHAKA-FLIX-7/English Movies/(1999)/Fight Club.mkv",
    url="http://172.16.50.7/.../Fight Club.mkv",
    quality="1080p",
)
```

### Example 8: Heal broken URLs (Doctor)

```python
from resources.lib.doctor import Doctor
from resources.lib.core.http import HttpClient
from resources.lib.db.manager import DatabaseManager

db = DatabaseManager(DB_PATH)
http = HttpClient()
doctor = Doctor(http, db, similarity_threshold=0.75)
results = doctor.run()
# results: {'checked': N, 'ok': N, 'broken': N, 'fixed': N, 'unfixed': N, 'details': [...]}
db.close_all()
```

---

## Troubleshooting — Frequent Development Issues

| Issue | Likely Cause | Fix / Check |
|-------|--------------|-------------|
| **ImportError: No module named 'xbmc'** | Running `addon.py` or `service.py` outside Kodi | These files require Kodi. Test pure logic via `tests/` with mocks instead. |
| **Tests fail with `ModuleNotFoundError: resources.lib.metadata`** | Test file didn't mock `resources.lib.metadata` before import | Add the mock block from `tests/conftest.py` at the top of your test file. |
| **No movies appear after indexing** | No TMDB match, or year is `None`, or DB path unwritable | Check Kodi log (`xbmc.LOGERROR`). Unmatched movies are stored under a pseudo-id and should still appear. Verify `special://temp/plugin.video.bdix/` is writable. |
| **Playback resolves to wrong quality** | `source_selection` setting or quality rank | `QUALITY_RANK` in `resources/lib/db/base.py` maps quality strings to ranks. `select_source` in `resources/lib/core/library.py` sorts by `rank DESC`. Check the setting value. |
| **Scrape is slow / times out** | `request_delay` setting, many servers, no limit | Reduce concurrent load by raising `request_delay` or setting `scrape_limit`. Each server is crawled sequentially. |
| **Broken URLs after server file rename** | Source URL no longer exists | Run the Doctor: `Runscript(plugin.video.bdix,action=doctor)`. It HEAD-checks every source and fuzzy-matches replacements in the parent folder. |
| **TMDb lookup fails for obscure titles** | Filename title/year mismatch | `match_filename` in `resources/lib/core/matcher.py` uses the LAST 4-digit year in the filename. Titles containing years (e.g. "2001: A Space Odyssey") can confuse it; the matcher intentionally picks the last year match. Consider improving `_YEAR_RE` logic in `matcher.py`. |
| **Service doesn't auto-scrape** | `auto_scrape` disabled, or `is_scrape_due` returns False | Check Settings → Indexing → "Enable automatic recurring indexing". Verify `last_scrape` timestamp and interval. `is_scrape_due` lives in `resources/lib/core/schedule.py`. |
| **Database locked / concurrent access** | `DatabaseManager` opened from multiple threads | `DatabaseManager` in `resources/lib/db/manager.py` uses `check_same_thread=False` but SQLite writes are serialized per connection. The scrape loop opens per-year DBs once and closes them at the end. Avoid sharing a single `DatabaseManager` across threads without external locking. |
| **HTML parse fails on a server** | Server isn't h5ai, or uses JS-only listing | The scraper parses h5ai's **fallback HTML table** (noscript/JS-disabled view). If the server serves a different index format, `_H5AiRowParser` won't find rows. Verify the URL returns the h5ai fallback table. |
| **Pseudo-ID collisions** | Two unmatched movies get the same MD5-derived pseudo-id | `pseudo_id()` hashes the URL (movies) or title (TV). Collisions are astronomically unlikely for distinct URLs/titles but possible. Real TMDB ids take precedence when lookup succeeds. |

### Debug Logging

Enable verbose logging in Kodi (Settings → System → Logging → Verbose) and watch the Kodi log for `BDIX:` prefixed lines:

```text
BDIX: addon.py module loaded, id=plugin.video.bdix name=BDIX version=1.0.1
BDIX: main() called: addon_handle=1 base_url=plugin://plugin.video.bdix/ action=browse
BDIX service: indexed 3 servers, 150 videos, 120 movies, 120 sources
BDIX Doctor: fixed movie URL: http://.../old.mkv -> http://.../new.mkv
```


### Notifications

- **Notifications** via `resources.lib.core.notify`:
  - `notify(title, message, icon=..., time=..., sound=True, addon=None, throttle_key=None, throttle_seconds=0)` wraps `xbmcgui.Dialog().notification()`. Default title = addon name; default icon `NOTIFICATION_INFO`. Convenience: `notify_info`, `notify_warning`, `notify_error`.
  - `ProgressOverlay` wraps `xbmcgui.DialogProgressBG` for non-blocking progress (Aggressive mode).
  - Settings: `startup_notifications`, `scraping_notifications`, `connection_notifications`, `indexing_error_notifications`, `scrape_notify_frequency` (aggressive|moderate|minimal), `scrape_notify_batch_size`, `scrape_notify_movies`, `scrape_notify_shows`, `index_prompt_shown`. Toggles default true; frequency defaults minimal.
  - Kodi settings.xml has no conditional visibility; dependency between settings (e.g., Movies/Shows toggles require Scraping Notifications + Aggressive) is enforced in code and noted in the setting label.
  - First-run prompt (`index_prompt_shown`): sticky yes/no on first open; "No" disables auto_scrape and scrape_on_start.

---

## Glossary

| Term | Meaning |
|------|---------|
| **h5ai** | A PHP-based file directory indexer. BDIX parses its fallback HTML table (no JS required). |
| **TMDB** | The Movie Database (themoviedb.org). Primary metadata source. |
| **TVDB** | TheTVDB.com. Fallback metadata source for TV. |
| **Pseudo-id** | A negative integer derived from MD5(url) or MD5(title), used as a primary key when a real TMDB/TVDB id is unavailable. |
| **scrape** | One crawling cycle: fetch h5ai listings, match filenames, enrich metadata, store to DB. |
| **incremental scan** | Broad-scan folders, compare file counts against `scanned_folders`, deep-scan only changed folders. |
| **plugin:// URL** | Kodi's internal URL scheme for add-ons: `plugin://plugin.video.bdix/?action=...`. |
| **Add-on handle** | Integer passed as `sys.argv[1]` by Kodi; identifies this add-on invocation in `xbmcplugin` calls. |
| **Doctor** | The URL-healing tool (`action=doctor`) that checks source existence and rewrites broken URLs. |

---

*End of Developer Guide. For questions about Kodi add-on development generally, see the [official Kodi add-on documentation](https://kodi.wiki/view/Add-on_development).*

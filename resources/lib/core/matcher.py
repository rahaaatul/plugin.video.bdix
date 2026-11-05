"""
Filename matcher — extracts (title, year, confidence) from a video filename.

Handles common scene naming patterns:
    12.Angry.Men.1957.720p.BluRay.x264.mkv
    Citizen.Kane.1941.1080p.mkv
    Pulp_Fiction_1994_720p.mkv

Also handles anime-style filenames with bracketed release groups, checksums,
and quality tags (inspired by Kodi's advancedsettings.xml tvshowmatching):
    [SHiN-gx] Fight Ippatsu! Juuden-chan!! - Special 1 [720x480 AR h.264 FLAC][v2][FF09021F].mkv
    [gg]_Chuunibyou_Demo_Koi_ga_Shitai!_-_01_[5B6EFD1F].mkv
    [Coalgirls] Yuru Yuri 02 (1280x720 Blu-Ray FLAC) [43E5A6B4].mkv
    [Triad]_Dokuro-chan_-_01-02 [12345678].mkv
"""

import re
from pathlib import Path

try:
    import xbmc
except ImportError:
    xbmc = None

from resources.lib.core.telemetry import log

# 4-digit year, 1900-2099
_YEAR_RE = re.compile(r"\b(19\d\d|20\d\d)\b")

# Tokens that are quality/codec/release-group, not part of the title
_NOISE_TOKENS = {
    "720p",
    "1080p",
    "480p",
    "2160p",
    "4k",
    "hd",
    "sd",
    "bluray",
    "blu-ray",
    "brrip",
    "bdrip",
    "x264",
    "x265",
    "h264",
    "h265",
    "hevc",
    "web-dl",
    "webdl",
    "webrip",
    "hdrip",
    "dvdrip",
    "dvdscr",
    "esub",
    "subs",
    "subtitle",
    "yify",
    "yts",
    "rarbg",
    "ettv",
    "eztv",
    "pahe",
    "remux",
    "dts",
    "dd51",
    "dd5.1",
    "ac3",
    "aac",
    "mp4",
    "mkv",
    "avi",
    "mov",
    "wmv",
    "flv",
    "webm",
}

# Anime markers indicating specials/OVAs (season 0 indicator)
_ANIME_MARKER_RE = re.compile(
    r"\b(Special|SP|OVA|OAV|Picture Drama)\b", re.IGNORECASE
)

# Leading release group in brackets: [Coalgirls], [gg], [SHiN-gx]
_LEADING_GROUP_RE = re.compile(r"^\[[^\]]+\]\s*")

# Trailing 8-char hex checksum: [FF09021F], [5B6EFD1F]
_CHECKSUM_RE = re.compile(r"\s*\[[0-9a-fA-F]{8}\]\s*$")

# Quality/codec info in square brackets: [720p], [BluRay], [x264], [FLAC]
_BRACKETED_QUALITY_RE = re.compile(
    r"\s*\[[^\]]*?(?:\d{3,4}p|4k|2160p|bluray|blu.?ray|brrip|bdrip|x26[45]|h26[45]|hevc|web.?dl|webrip|hdrip|dvdrip|dvdscr|flac|aac|dts|truehd|atmos|kbps|bit|remux)[^\]]*\]\s*",
    re.IGNORECASE,
)

# Quality/codec info in parentheses: (1280x720 Blu-Ray FLAC), (BluRay)
_PAREN_QUALITY_RE = re.compile(
    r"\s*\([^)]*?(?:\d{3,4}p|4k|2160p|bluray|blu.?ray|brrip|bdrip|x26[45]|h26[45]|hevc|web.?dl|webrip|hdrip|dvdrip|dvdscr|flac|aac|dts|truehd|atmos|kbps|bit|remux)[^)]*\)\s*",
    re.IGNORECASE,
)

# Any remaining bracketed content (tags, groups, etc.)
_BRACKETED_ANY_RE = re.compile(r"\s*\[[^\]]+\]\s*")


def _clean_token(tok):
    """Lowercase, strip punctuation, return cleaned token."""
    return tok.strip("._-[](){}'\"").lower()


def match_filename(filename, path_year=None):
    if xbmc is not None:
        log(f"BDIX MATCHER: matching {filename}", xbmc.LOGDEBUG)
    """
    Extract (title, year, confidence) from a video filename.

    Args:
        filename: video file name (e.g. "12.Angry.Men.1957.720p.mkv")
        path_year: optional year hint from the parent folder path
                   (e.g. 1995 from "(1995)/"), used when the filename
                   has no year of its own

    Returns:
        title: str or None — cleaned title, or None if unparseable
        year: int or None — 4-digit year, or None if not found
        confidence: float — 0.0 to 1.0, higher = more confident
    """
    if not filename:
        return None, None, 0.0

    # Strip extension
    name = Path(filename).stem
    if not name:
        return None, None, 0.0

    # --- Strip metadata brackets ---
    # Leading release group: [Coalgirls], [gg], [SHiN-gx]
    name = _LEADING_GROUP_RE.sub("", name)
    # Trailing 8-char hex checksum: [FF09021F], [5B6EFD1F]
    name = _CHECKSUM_RE.sub(" ", name)
    # Quality/codec info in square brackets: [720p], [BluRay], [x264], [FLAC]
    name = _BRACKETED_QUALITY_RE.sub(" ", name)
    # Quality/codec info in parentheses: (1280x720 Blu-Ray FLAC)
    name = _PAREN_QUALITY_RE.sub(" ", name)
    # Any remaining bracketed content (tags, groups, etc.)
    name = _BRACKETED_ANY_RE.sub(" ", name)

    # Normalize whitespace
    name = re.sub(r"\s+", " ", name).strip()

    # Replace dots/underscores with spaces, then split into tokens
    name_spaces = name.replace(".", " ").replace("_", " ")
    raw_tokens = name_spaces.split()
    tokens = [_clean_token(t) for t in raw_tokens if _clean_token(t)]

    # Find the year — use the LAST 4-digit year match, since years early in
    # the filename are often part of the title (e.g. "2001: A Space Odyssey")
    year_idx = None
    year_val = None
    for i, tok in enumerate(tokens):
        m = _YEAR_RE.fullmatch(tok)
        if m:
            year_idx = i
            year_val = int(m.group(1))

    if year_idx is None:
        # No year in filename — fall back to path hint if available
        if path_year is not None:
            # Build title from all tokens (no year token to exclude)
            title_tokens = [
                tok.strip("._-[](){}'\"")
                for tok in raw_tokens
                if _clean_token(tok) and _clean_token(tok) not in _NOISE_TOKENS
            ]
            title = " ".join(title_tokens).strip() or None
            return title, path_year, 0.6

        # No year found at all — return whatever title-like tokens remain, low confidence
        title_tokens = [t for t in raw_tokens if t not in ("",)]
        title = " ".join(title_tokens).strip() or None
        return title, None, 0.2

    # Build title from tokens before the year, excluding noise
    title_tokens = []
    for tok in raw_tokens[:year_idx]:
        clean = _clean_token(tok)
        if clean and clean not in _NOISE_TOKENS:
            title_tokens.append(tok.strip("._-[](){}'\""))

    title = " ".join(title_tokens).strip() if title_tokens else None

    # Confidence: high if we have both title and year
    confidence = 0.9 if (title and year_val) else 0.5

    return title, year_val, confidence

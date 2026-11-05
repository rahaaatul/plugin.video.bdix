"""
BDIX core.score — rating scale normalization to Kodi's 1-10 integer scale.

Source scales: MAL=10, AniList=100, TVDB=10000, TMDB=10, stars5=5.
"""


_SCALE_MAX = {"10": 10, "100": 100, "10000": 10000, "5": 5}


def normalize_score(raw_score, from_scale):
    """Convert any rating scale to Kodi's 1-10 integer scale.

    Returns an int in [1, 10], or None if raw_score is None or the scale
    is invalid.
    """
    max_val = _SCALE_MAX.get(str(from_scale), 10)
    if max_val <= 0 or raw_score is None:
        return None
    return max(1, min(10, round(raw_score / max_val * 10)))

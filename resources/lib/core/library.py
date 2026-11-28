"""
Library integration helpers — pure functions for turning database records
into Kodi ListItem properties and selecting a playable source.

No xbmc imports here so the functions can be unit-tested outside Kodi.
"""

import json

try:
    import xbmc
except ImportError:
    xbmc = None

from resources.lib.core.telemetry import log


def _parse_artwork(item):
    """Parse artwork from a database record dict.

    Returns a dict of Kodi art keys (poster, thumb, fanart, clearlogo,
    keyart, set.poster, set.fanart).
    """
    art = {}
    if item.get("poster_url"):
        art["poster"] = item["poster_url"]
        art["thumb"] = item["poster_url"]
        art["icon"] = item["poster_url"]
    if item.get("backdrop_url"):
        art["fanart"] = item["backdrop_url"]
    if item.get("artwork"):
        try:
            aw = json.loads(item["artwork"])
            if aw.get("clearlogo"):
                logos = aw["clearlogo"]
                if logos and len(logos) > 0:
                    art["clearlogo"] = logos[0]["url"]
            if aw.get("landscape"):
                landscapes = aw["landscape"]
                if landscapes and len(landscapes) > 0:
                    art["landscape"] = landscapes[0]["url"]
            if aw.get("keyart"):
                keyarts = aw["keyart"]
                if keyarts and len(keyarts) > 0:
                    art["keyart"] = keyarts[0]["url"]
            if aw.get("set.poster"):
                sps = aw["set.poster"]
                if sps and len(sps) > 0:
                    art["set.poster"] = sps[0]["url"]
            if aw.get("set.fanart"):
                sfs = aw["set.fanart"]
                if sfs and len(sfs) > 0:
                    art["set.fanart"] = sfs[0]["url"]
            if aw.get("set.landscape"):
                sls = aw["set.landscape"]
                if sls and len(sls) > 0:
                    art["set.landscape"] = sls[0]["url"]
            if aw.get("set.keyart"):
                sks = aw["set.keyart"]
                if sks and len(sks) > 0:
                    art["set.keyart"] = sks[0]["url"]
            if aw.get("clearart"):
                cas = aw["clearart"]
                if cas and len(cas) > 0:
                    art["clearart"] = cas[0]["url"]
            if aw.get("discart"):
                das = aw["discart"]
                if das and len(das) > 0:
                    art["discart"] = das[0]["url"]
            if aw.get("banner"):
                bas = aw["banner"]
                if bas and len(bas) > 0:
                    art["banner"] = bas[0]["url"]
        except (ValueError, TypeError):
            pass
    return art


def select_source(
    sources: list[dict], mode: str | None = None
) -> tuple[str | None, dict | list[dict] | None]:
    if xbmc is not None:
        log(
            f"BDIX LIB: select_source mode={mode} sources={len(sources)}",
            xbmc.LOGDEBUG,
        )
    """
    Choose a playable source from a ranked list.

    Args:
        sources: list of dicts with 'url', 'quality', 'rank' keys,
                 pre-sorted best-first (rank DESC).
        mode: 'auto_highest', 'auto_lowest', or 'ask'

    Returns:
        (url, source_dict) or (None, source_dict) for 'ask',
        or (None, None) if no sources.
    """
    if not sources:
        return None, None

    # Sort best-first by rank (highest rank = best quality)
    ranked = sorted(sources, key=lambda s: s.get("rank", 0), reverse=True)

    if mode == "ask":
        # Caller is responsible for showing a source-selection dialog
        return None, ranked

    if mode == "auto_lowest":
        source = ranked[-1]
    else:  # auto_highest or anything else
        source = ranked[0]

    return source["url"], source


def movie_to_item(movie: dict) -> dict:
    if xbmc is not None:
        log("BDIX LIB: movie_to_item title={}".format(movie.get("title", "?")), xbmc.LOGDEBUG)
    """
    Convert a database movie dict into a flat dict of ListItem properties.

    Args:
        movie: dict from MediaDatabase.get_media() — includes 'sources' list

    Returns:
        dict with keys: tmdb_id, title, year, poster, plot, is_playable,
        source_url, source_quality
    """
    sources = movie.get("sources", [])

    if sources:
        source_url = sources[0]["url"]  # pre-sorted best-first
        source_quality = sources[0]["quality"]
        is_playable = True
    elif movie.get("source_url"):
        # list_movies() returns flat source_url/source_quality keys
        source_url = movie.get("source_url")
        source_quality = movie.get("source_quality")
        is_playable = True
    else:
        source_url = None
        source_quality = None
        is_playable = False

    try:
        collection = json.loads(movie.get("collection") or "{}") or {}
    except (ValueError, TypeError):
        collection = {}
    if not isinstance(collection, dict):
        collection = {}

    return {
        "id": movie.get("id"),
        "tmdb_id": movie.get("tmdb_id"),
        "tvdb_id": movie.get("tvdb_id"),
        "anime": movie.get("anime"),
        "anidb_id": movie.get("anidb_id"),
        "anilist_id": movie.get("anilist_id"),
        "mal_id": movie.get("mal_id"),
        "title": movie.get("title") or "",
        "original_title": movie.get("original_title") or "",
        "year": movie.get("year"),
        "poster": movie.get("poster") or "",
        "poster_url": movie.get("poster_url") or "",
        "backdrop_url": movie.get("backdrop_url") or "",
        "plot": movie.get("plot") or "",
        "tagline": movie.get("tagline") or "",
        "rating": movie.get("rating"),
        "vote_count": movie.get("vote_count"),
        "genres": movie.get("genres") or "",
        "studio": movie.get("studio") or "",
        "country": movie.get("country") or "",
        "runtime": movie.get("runtime"),
        "premiered": movie.get("premiered") or "",
        "cast": movie.get("cast") or "",
        "writers": movie.get("writers") or "",
        "directors": movie.get("directors") or "",
        "tags": movie.get("tags") or "",
        "ratings": movie.get("ratings") or "",
        "uniqueids": movie.get("uniqueids") or "",
        "artwork": movie.get("artwork") or {},
        "mpaa": movie.get("mpaa") or "",
        "trailer": movie.get("trailer") or "",
        "collection": collection,
        "settitle": collection.get("name", ""),
        "setid": collection.get("id", ""),
        "top250": movie.get("top250"),
        "is_playable": is_playable,
        "source_url": source_url,
        "source_quality": source_quality,
    }

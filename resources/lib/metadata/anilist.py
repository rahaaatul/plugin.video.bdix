"""
BDIX metadata.anilist — AniList GraphQL client + MAL (Jikan) search client.

MAL is the canonical search source (better title matching). AniList provides
ID mapping (MAL<->AniList) and enrichment (scores, genres, studios, etc.).
"""

import json

from resources.lib.core.http import HttpClient

ANILIST_BASE_URL = "https://graphql.anilist.co"
JIKAN_BASE_URL = "https://api.jikan.moe/v4"


class MALClient:
    """MAL anime search via Jikan v4 API (or Tenrai proxy).

    Returns dicts keyed by mal_id plus metadata fields.
    """

    def __init__(self, http_client=None, base_url=None):
        self.http = http_client or HttpClient(delay=0.35)  # ~3 req/sec
        self.base_url = base_url or JIKAN_BASE_URL

    def search_anime(self, title, year=None):
        """Search MAL for an anime by title and optional year.

        Returns dict with mal_id, title, synopsis, score, genres, studios,
        aired, episodes, status, source, rating — or None.
        """
        params = {"q": title, "sfw": True}
        if year:
            params["year"] = str(year)

        ok, body, _error = self.http.get(
            self.base_url + "/anime", params=params, timeout=15
        )
        if not ok or not body:
            return None
        try:
            data = json.loads(body)
        except (ValueError, TypeError):
            return None

        results = data.get("data", [])
        if not results:
            return None

        r = results[0]
        return {
            "mal_id": r.get("mal_id"),
            "title": r.get("title"),
            "synopsis": r.get("synopsis"),
            "score": r.get("score"),
            "genres": [g.get("name") for g in (r.get("genres") or []) if g.get("name")],
            "studios": [s.get("name") for s in (r.get("studios") or []) if s.get("name")],
            "aired": r.get("aired"),
            "episodes": r.get("episodes"),
            "status": r.get("status"),
            "source": "mal",
            "rating": r.get("rating"),
        }

    def get_anime_by_id(self, mal_id):
        """Fetch MAL anime details by MAL ID."""
        ok, body, _error = self.http.get(
            f"{self.base_url}/anime/{mal_id}", timeout=15
        )
        if not ok or not body:
            return None
        try:
            data = json.loads(body)
        except (ValueError, TypeError):
            return None
        if not data.get("data"):
            return None
        return data["data"]


class AniListClient:
    """AniList GraphQL client — ID mapping + enrichment."""

    def __init__(self, http_client=None, base_url=None):
        self.http = http_client or HttpClient(delay=0.67)  # ~90 req/min
        self.base_url = base_url or ANILIST_BASE_URL

    def _graphql(self, query, variables):
        """POST a GraphQL query to AniList. Returns parsed JSON or None."""
        ok, body, _error = self.http.post(
            self.base_url,
            json_data={"query": query, "variables": variables},
            timeout=15,
        )
        if not ok or not body:
            return None
        try:
            return json.loads(body)
        except (ValueError, TypeError):
            return None

    def map_from_mal(self, mal_id):
        """Map MAL ID → AniList ID via GraphQL Media(idMal:)."""
        query = """
        query ($id: Int, $type: MediaType) {
          Media (idMal: $id, type: $type) {
            id
            idMal
          }
        }
        """
        res = self._graphql(query, {"id": int(mal_id), "type": "ANIME"})
        if not res or res.get("errors"):
            return None
        media = res.get("data", {}).get("Media")
        if not media:
            return None
        return media.get("id")

    def map_to_mal(self, anilist_id):
        """Map AniList ID → MAL ID via GraphQL Media(id:)."""
        query = """
        query ($id: Int, $type: MediaType) {
          Media (id: $id, type: $type) {
            id
            idMal
          }
        }
        """
        res = self._graphql(query, {"id": int(anilist_id), "type": "ANIME"})
        if not res or res.get("errors"):
            return None
        media = res.get("data", {}).get("Media")
        if not media:
            return None
        return media.get("idMal")

    def search_by_mal_id(self, mal_id):
        """Full AniList metadata by MAL ID (map + enrich)."""
        anilist_id = self.map_from_mal(mal_id)
        if anilist_id is None:
            return None
        return self.get_anime_by_id(anilist_id)

    def get_anime_by_id(self, anilist_id):
        """Full anime metadata by AniList ID via GraphQL."""
        query = """
        query ($id: Int, $type: MediaType) {
          Media (id: $id, type: $type) {
            id
            idMal
            title { romaji english native userPreferred }
            synonyms
            type
            format
            status
            episodes
            duration
            source
            countryOfOrigin
            genres
            tags { name }
            studios { edges { node { name } } }
            averageScore
            meanScore
            popularity
            favourites
            trailer { id site }
            coverImage { large extraLarge }
            bannerImage
            startDate { year month day }
            endDate { year month day }
            season
            seasonYear
            nextAiringEpisode { episode }
            description(asHtml: false)
            externalLinks { url site }
          }
        }
        """
        res = self._graphql(query, {"id": int(anilist_id), "type": "ANIME"})
        if not res or res.get("errors"):
            return None
        media = res.get("data", {}).get("Media")
        if not media:
            return None

        studios = []
        for edge in (media.get("studios") or {}).get("edges", []) or []:
            node = edge.get("node", {})
            if node.get("name"):
                studios.append(node["name"])

        return {
            "anilist_id": media.get("id"),
            "mal_id": media.get("idMal"),
            "title": media.get("title") or {},
            "synonyms": media.get("synonyms") or [],
            "type": media.get("type"),
            "format": media.get("format"),
            "status": media.get("status"),
            "episodes": media.get("episodes"),
            "duration": media.get("duration"),
            "source": media.get("source"),
            "countryOfOrigin": media.get("countryOfOrigin"),
            "genres": media.get("genres") or [],
            "tags": [t.get("name") for t in (media.get("tags") or []) if t.get("name")],
            "studios": studios,
            "averageScore": media.get("averageScore"),
            "meanScore": media.get("meanScore"),
            "popularity": media.get("popularity"),
            "favourites": media.get("favourites"),
            "trailer": media.get("trailer"),
            "coverImage": media.get("coverImage") or {},
            "bannerImage": media.get("bannerImage"),
            "startDate": media.get("startDate"),
            "endDate": media.get("endDate"),
            "season": media.get("season"),
            "seasonYear": media.get("seasonYear"),
            "synopsis": media.get("description"),
            "externalLinks": media.get("externalLinks") or [],
        }

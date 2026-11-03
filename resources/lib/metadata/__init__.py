"""
BDIX metadata — metadata enrichment clients.

Subpackages:
    metadata.base  — _BaseClient (rate-limited HTTP client with TMDB/TVDB config)
    metadata.tmdb  — TMDBClient (TMDb v3 API)
    metadata.tvdb  — TVDBClient (TVDb v4 API)
    metadata.unified — MetadataClient (TMDB primary, TVDB fallback) + lookup_* helpers
"""

__all__: list[str] = []

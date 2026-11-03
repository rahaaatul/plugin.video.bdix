"""
BDIX scrape — indexing pipelines.

Subpackages:
    scrape.scraper        — H5aiScraper (h5ai directory crawler)
    scrape.movie_pipeline — run_scrape (movie indexing)
    scrape.tv_pipeline    — run_scrape_tv (TV indexing)
    scrape.parallel       — run_scrape_all (parallel movie + TV)
    scrape.incremental    — run_scrape_incremental (folder-change detection)
    scrape.service_cycle  — run_indexing_cycle (single scrape cycle)
"""

__all__: list[str] = []

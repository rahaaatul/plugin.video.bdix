"""
TDD tests for resources/lib/scrape.scraper — H5aiScraper.

Tests use a fake HTTP client that returns canned h5ai HTML, so no network
calls are made.
"""

from resources.lib.scrape.providers.dhakaflix.english_movies import (
    DhakaFlixEnglishMoviesPlugin as H5aiScraper,
)

H5AI_ROOT = """<!DOCTYPE html><html><body>
<div id="fallback"><table>
<tr><td class="fb-i"><img alt="folder-parent"/></td>
    <td class="fb-n"><a href="..">Parent Directory</a></td></tr>
<tr><td class="fb-i"><img alt="folder"/></td>
    <td class="fb-n"><a href="/BDIX-7/English%20Movies/(1957)/">(1957)</a></td></tr>
<tr><td class="fb-i"><img alt="folder"/></td>
    <td class="fb-n"><a href="/BDIX-7/English%20Movies/Alfred%20Hitchcock/">Alfred Hitchcock</a></td></tr>
<tr><td class="fb-i"><img alt="file"/></td>
    <td class="fb-n"><a href="/BDIX-7/English%20Movies/Sample%20Trailer.mp4">Sample Trailer.mp4</a></td></tr>
</table></div></body></html>"""

H5AI_YEAR_FOLDER = """<!DOCTYPE html><html><body>
<div id="fallback"><table>
<tr><td class="fb-i"><img alt="folder-parent"/></td>
    <td class="fb-n"><a href="..">Parent Directory</a></td></tr>
<tr><td class="fb-i"><img alt="folder"/></td>
    <td class="fb-n"><a href="/BDIX-7/English%20Movies/(1957)/12%20Angry%20Men%20(1957)%20720p/">12 Angry Men (1957) 720p</a></td></tr>
<tr><td class="fb-i"><img alt="folder"/></td>
    <td class="fb-n"><a href="/BDIX-7/English%20Movies/(1957)/Citizen%20Kane%20(1941)%201080p/">Citizen Kane (1941) 1080p</a></td></tr>
</table></div></body></html>"""

H5AI_MOVIE_FOLDER_720P = """<!DOCTYPE html><html><body>
<div id="fallback"><table>
<tr><td class="fb-i"><img alt="folder-parent"/></td>
    <td class="fb-n"><a href="..">Parent Directory</a></td></tr>
<tr><td class="fb-i"><img alt="file"/></td>
    <td class="fb-n"><a href="/BDIX-7/English%20Movies/(1957)/12%20Angry%20Men%20(1957)%20720p/12.Angry.Men.1957.720p.mkv">12.Angry.Men.1957.720p.mkv</a></td></tr>
<tr><td class="fb-i"><img alt="file"/></td>
    <td class="fb-n"><a href="/BDIX-7/English%20Movies/(1957)/12%20Angry%20Men%20(1957)%20720p/subtitle.srt">subtitle.srt</a></td></tr>
</table></div></body></html>"""

H5AI_MOVIE_FOLDER_1080P = """<!DOCTYPE html><html><body>
<div id="fallback"><table>
<tr><td class="fb-i"><img alt="folder-parent"/></td>
    <td class="fb-n"><a href="..">Parent Directory</a></td></tr>
<tr><td class="fb-i"><img alt="file"/></td>
    <td class="fb-n"><a href="/BDIX-7/English%20Movies/(1957)/Citizen%20Kane%20(1941)%201080p/Citizen.Kane.1941.1080p.mkv">Citizen.Kane.1941.1080p.mkv</a></td></tr>
</table></div></body></html>"""


def test_scrape_root_returns_video_and_folders(http_client):
    """Root listing finds year folders and recurses into them."""
    responses = {
        "http://172.16.50.7/BDIX-7/English%20Movies/": (True, H5AI_ROOT, None),
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/": (
            True,
            H5AI_YEAR_FOLDER,
            None,
        ),
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/12%20Angry%20Men%20(1957)%20720p/": (
            True,
            H5AI_MOVIE_FOLDER_720P,
            None,
        ),
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/Citizen%20Kane%20(1941)%201080p/": (
            True,
            H5AI_MOVIE_FOLDER_1080P,
            None,
        ),
        "http://172.16.50.7/BDIX-7/English%20Movies/Sample%20Trailer.mp4": (
            True,
            "",
            None,
        ),
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/12%20Angry%20Men%20(1957)%20720p/12.Angry.Men.1957.720p.mkv": (
            True,
            "",
            None,
        ),
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/Citizen%20Kane%20(1941)%201080p/Citizen.Kane.1941.1080p.mkv": (
            True,
            "",
            None,
        ),
    }
    http_client.responses = responses
    scraper = H5aiScraper(http_client, "http://172.16.50.7/BDIX-7/English%20Movies/")
    items = list(scraper.crawl_movies(""))
    assert len(http_client.calls) >= 1
    urls = {item["url"] for item in items}
    assert (
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/12%20Angry%20Men%20(1957)%20720p/12.Angry.Men.1957.720p.mkv"
        in urls
    )
    assert (
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/Citizen%20Kane%20(1941)%201080p/Citizen.Kane.1941.1080p.mkv"
        in urls
    )


def test_scrape_skips_non_video_files(http_client):
    """Subtitle files and other non-video extensions are excluded."""
    responses = {
        "http://172.16.50.7/BDIX-7/English%20Movies/": (True, H5AI_ROOT, None),
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/": (
            True,
            H5AI_YEAR_FOLDER,
            None,
        ),
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/12%20Angry%20Men%20(1957)%20720p/": (
            True,
            H5AI_MOVIE_FOLDER_720P,
            None,
        ),
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/Citizen%20Kane%20(1941)%201080p/": (
            True,
            H5AI_MOVIE_FOLDER_1080P,
            None,
        ),
    }
    http_client.responses = responses
    scraper = H5aiScraper(http_client, "http://172.16.50.7/BDIX-7/English%20Movies/")
    items = list(scraper.crawl_movies(""))
    srt_urls = [item["url"] for item in items if "subtitle.srt" in item["url"]]
    assert srt_urls == []


def test_scrape_tags_quality_from_folder_name(http_client):
    """Video source quality is inferred from the parent folder name."""
    responses = {
        "http://172.16.50.7/BDIX-7/English%20Movies/": (True, H5AI_ROOT, None),
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/": (
            True,
            H5AI_YEAR_FOLDER,
            None,
        ),
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/12%20Angry%20Men%20(1957)%20720p/": (
            True,
            H5AI_MOVIE_FOLDER_720P,
            None,
        ),
        "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/Citizen%20Kane%20(1941)%201080p/": (
            True,
            H5AI_MOVIE_FOLDER_1080P,
            None,
        ),
    }
    http_client.responses = responses
    scraper = H5aiScraper(http_client, "http://172.16.50.7/BDIX-7/English%20Movies/")
    items = list(scraper.crawl_movies(""))
    by_url = {item["url"]: item for item in items if item["type"] == "video"}
    assert (
        by_url[
            "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/12%20Angry%20Men%20(1957)%20720p/12.Angry.Men.1957.720p.mkv"
        ]["quality"]
        == "720p"
    )
    assert (
        by_url[
            "http://172.16.50.7/BDIX-7/English%20Movies/(1957)/Citizen%20Kane%20(1941)%201080p/Citizen.Kane.1941.1080p.mkv"
        ]["quality"]
        == "1080p"
    )


def test_scrape_handles_http_error_gracefully(http_client):
    """A failed HTTP response stops recursion for that branch without crashing."""
    responses = {
        "http://172.16.50.7/BDIX-7/English%20Movies/": (False, "", "server down"),
    }
    http_client.responses = responses
    bad_scraper = H5aiScraper(http_client, "http://172.16.50.7/BDIX-7/English%20Movies/")
    items = list(bad_scraper.crawl_movies(""))
    assert items == []

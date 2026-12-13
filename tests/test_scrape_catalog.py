import pytest

from src.scrape_catalog import (
    BASE_URL,
    LISTING_URL,
    download_catalog,
    extract_course_urls,
    fetch_html,
    slug_from_url,
)

LISTING = """
<html><body>
<h3><a href="https://catalog.csun.edu/academics/comp/courses/comp-100/">COMP 100. Computers (3)</a></h3>
<h3><a href="/academics/comp/courses/comp-380l/">COMP 380/L. Software Engineering (2/1)</a></h3>
<h3><a href="https://catalog.csun.edu/academics/comp/courses/comp-100/">duplicate</a></h3>
<a href="https://catalog.csun.edu/academics/comp/courses/">the listing itself</a>
<a href="https://catalog.csun.edu/academics/phil/courses/phil-230/">another department</a>
<a href="https://www.csun.edu/">campus home</a>
</body></html>
"""

COMP_100 = f"{BASE_URL}/academics/comp/courses/comp-100/"
COMP_380L = f"{BASE_URL}/academics/comp/courses/comp-380l/"


class FakeResponse:
    def __init__(self, text, status_code=200):
        self.content = text.encode("utf-8")
        self.status_code = status_code


class FakeSession:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def get(self, url, timeout=None):
        self.calls.append(url)
        if url in self.pages:
            return FakeResponse(self.pages[url])
        return FakeResponse("", 404)


class FlakySession:
    def __init__(self):
        self.calls = 0

    def get(self, url, timeout=None):
        self.calls += 1
        if self.calls < 3:
            return FakeResponse("", 503)
        return FakeResponse("<html>ok</html>")


def no_sleep(seconds):
    return None


def make_session():
    return FakeSession(
        {
            LISTING_URL: LISTING,
            COMP_100: "<html>Course: COMP 100</html>",
            COMP_380L: "<html>Course: COMP 380/L requires \u201cC-\u201d or better</html>",
        }
    )


def test_extract_keeps_only_unique_comp_course_pages_in_order():
    assert extract_course_urls(LISTING) == [COMP_100, COMP_380L]


def test_slug_from_url():
    assert slug_from_url(COMP_380L) == "comp-380l"


def test_fetch_retries_server_errors():
    session = FlakySession()
    assert fetch_html(session, COMP_100, sleep=no_sleep) == "<html>ok</html>"
    assert session.calls == 3


def test_fetch_does_not_retry_404():
    session = FakeSession({})
    with pytest.raises(RuntimeError):
        fetch_html(session, COMP_100, sleep=no_sleep)
    assert len(session.calls) == 1


def test_download_writes_files_and_second_run_uses_cache(tmp_path):
    session = make_session()
    first = download_catalog(session, tmp_path, delay=0, sleep=no_sleep)
    assert first == {"found": 2, "downloaded": 2, "cached": 0, "failed": 0}
    assert (tmp_path / "comp-100.html").exists()
    assert (tmp_path / "_listing.html").exists()

    calls_before = len(session.calls)
    second = download_catalog(session, tmp_path, delay=0, sleep=no_sleep)
    assert second == {"found": 2, "downloaded": 0, "cached": 2, "failed": 0}
    assert len(session.calls) == calls_before


def test_curly_quotes_survive_the_round_trip(tmp_path):
    download_catalog(make_session(), tmp_path, delay=0, sleep=no_sleep)
    text = (tmp_path / "comp-380l.html").read_text(encoding="utf-8")
    assert "\u201cC-\u201d" in text


def test_failed_page_is_counted_not_fatal(tmp_path):
    session = FakeSession({LISTING_URL: LISTING, COMP_100: "<html>Course: COMP 100</html>"})
    stats = download_catalog(session, tmp_path, delay=0, sleep=no_sleep)
    assert stats["downloaded"] == 1
    assert stats["failed"] == 1
    assert not (tmp_path / "comp-380l.html").exists()


def test_limit_restricts_downloads(tmp_path):
    stats = download_catalog(make_session(), tmp_path, delay=0, limit=1, sleep=no_sleep)
    assert stats["found"] == 1
    assert stats["downloaded"] == 1


def test_empty_listing_raises(tmp_path):
    session = FakeSession({LISTING_URL: "<html></html>"})
    with pytest.raises(RuntimeError):
        download_catalog(session, tmp_path, delay=0, sleep=no_sleep)

import pytest

from src import scrape_programs
from src.scrape_programs import PROGRAM_URLS, download_programs


def test_delay_below_crawl_delay_is_refused(tmp_path):
    with pytest.raises(ValueError):
        download_programs(object(), tmp_path, delay=1.0)


def test_downloads_both_pages_and_waits_between_them(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(scrape_programs, "fetch_html", lambda session, url: calls.append(url) or "<html>x</html>")
    sleeps = []
    saved = download_programs(object(), tmp_path, delay=10.0, sleep=sleeps.append)
    assert calls == list(PROGRAM_URLS.values())
    assert sleeps == [10.0]
    assert [p.name for p in saved] == [f"{name}.html" for name in PROGRAM_URLS]


def test_cached_pages_are_not_fetched_again(tmp_path, monkeypatch):
    for name in PROGRAM_URLS:
        (tmp_path / f"{name}.html").write_text("cached", encoding="utf-8")
    monkeypatch.setattr(scrape_programs, "fetch_html", lambda session, url: pytest.fail("should not fetch"))
    sleeps = []
    download_programs(object(), tmp_path, sleep=sleeps.append)
    assert sleeps == []

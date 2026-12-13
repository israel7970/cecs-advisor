"""Download and cache the raw HTML of the CSUN course catalog.

Fetching and parsing are separate on purpose: we hit the website once,
politely, keep the raw HTML on disk, and every later parsing experiment runs
offline against that snapshot. The listing page truncates long descriptions,
so each course's own page is downloaded to get the full text.

Run from the project root:
    python -m src.scrape_catalog --limit 3
    python -m src.scrape_catalog
"""

import argparse
import logging
import re
import time
from pathlib import Path
from typing import Callable
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from src.generate_students import ROOT

logger = logging.getLogger(__name__)

CATALOG_YEAR = "2026-2027"
BASE_URL = "https://catalog.csun.edu"
LISTING_URL = f"{BASE_URL}/academics/comp/courses/"
RAW_DIR = ROOT / "data" / "raw" / "catalog_2026_2027"
LISTING_FILENAME = "_listing.html"
USER_AGENT = "CECS-Advisor-student-project/0.1 (academic use; low-volume)"
DEFAULT_DELAY = 10.0
TIMEOUT_SECONDS = 20
MAX_RETRIES = 3

COURSE_PATH = re.compile(r"^/academics/comp/courses/([a-z0-9-]+)/?$")

Sleeper = Callable[[float], None]


def extract_course_urls(listing_html: str, base_url: str = LISTING_URL) -> list[str]:
    """Return the unique per-course page URLs found on the listing page, in order."""
    soup = BeautifulSoup(listing_html, "html.parser")
    urls: list[str] = []
    seen: set[str] = set()
    for link in soup.find_all("a", href=True):
        absolute = urljoin(base_url, link["href"])
        parsed = urlparse(absolute)
        if parsed.netloc != urlparse(BASE_URL).netloc:
            continue
        match = COURSE_PATH.match(parsed.path)
        if not match:
            continue
        slug = match.group(1)
        if slug in seen:
            continue
        seen.add(slug)
        urls.append(f"{BASE_URL}/academics/comp/courses/{slug}/")
    return urls


def slug_from_url(url: str) -> str:
    """'https://.../courses/comp-380l/' -> 'comp-380l'."""
    return url.rstrip("/").rsplit("/", 1)[-1]


def fetch_html(session, url: str, retries: int = MAX_RETRIES, sleep: Sleeper = time.sleep) -> str:
    """GET a page as UTF-8 text. Retries network errors, HTTP 429 and 5xx; fails fast on other 4xx."""
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            response = session.get(url, timeout=TIMEOUT_SECONDS)
        except requests.RequestException as exc:
            last_error = exc
        else:
            if response.status_code == 200:
                return response.content.decode("utf-8", errors="replace")
            last_error = RuntimeError(f"{url} returned HTTP {response.status_code}")
            if response.status_code < 500 and response.status_code != 429:
                raise last_error
        if attempt < retries:
            wait = 2**attempt
            logger.warning("Attempt %d/%d failed for %s (%s); retrying in %ds", attempt, retries, url, last_error, wait)
            sleep(wait)
    raise RuntimeError(f"Giving up on {url}: {last_error}")


def write_atomic(path: Path, text: str) -> None:
    """Write via a temp file then rename, so an interrupted run never leaves a half-written file."""
    temp = path.with_suffix(path.suffix + ".part")
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)


def download_catalog(
    session,
    raw_dir: Path = RAW_DIR,
    delay: float = DEFAULT_DELAY,
    limit: int | None = None,
    refresh: bool = False,
    sleep: Sleeper = time.sleep,
) -> dict[str, int]:
    """Download the listing and every course page into raw_dir. Cached files are skipped."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    listing_path = raw_dir / LISTING_FILENAME
    if refresh or not listing_path.exists():
        listing_html = fetch_html(session, LISTING_URL, sleep=sleep)
        write_atomic(listing_path, listing_html)
        logger.info("Saved listing page to %s", listing_path)
        sleep(delay)
    else:
        listing_html = listing_path.read_text(encoding="utf-8")
        logger.info("Using cached listing page")

    urls = extract_course_urls(listing_html)
    if not urls:
        raise RuntimeError("No course links found on the listing page; the site layout may have changed")
    if limit is not None:
        urls = urls[:limit]

    stats = {"found": len(urls), "downloaded": 0, "cached": 0, "failed": 0}
    for position, url in enumerate(urls, start=1):
        slug = slug_from_url(url)
        path = raw_dir / f"{slug}.html"
        if path.exists() and not refresh:
            stats["cached"] += 1
            continue
        try:
            html = fetch_html(session, url, sleep=sleep)
        except RuntimeError as exc:
            logger.error("%s", exc)
            stats["failed"] += 1
        else:
            if "Course:" not in html:
                logger.warning("%s does not look like a course page", url)
            write_atomic(path, html)
            stats["downloaded"] += 1
            logger.info("[%d/%d] saved %s", position, len(urls), slug)
        sleep(delay)
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Download the CSUN catalog course pages")
    parser.add_argument("--limit", type=int, default=None, help="only download the first N courses")
    parser.add_argument("--delay", type=float, default=DEFAULT_DELAY, help="seconds between requests")
    parser.add_argument("--refresh", action="store_true", help="re-download even if cached")
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    stats = download_catalog(session, args.raw_dir, args.delay, args.limit, args.refresh)
    logger.info("Done: %s", stats)
    if stats["failed"]:
        raise SystemExit(f"{stats['failed']} downloads failed; re-run to retry only those.")


if __name__ == "__main__":
    main()

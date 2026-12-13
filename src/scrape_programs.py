"""Download the degree-program pages (raw HTML only, no parsing)."""

import argparse
import logging
import sys
import time
from pathlib import Path

import requests

from src.scrape_catalog import DEFAULT_DELAY, ROOT, fetch_html, write_atomic

logger = logging.getLogger(__name__)

PROGRAM_URLS = {
    "bs_computer_science": "https://catalog.csun.edu/academics/comp/programs/bs-computer-science/",
    "bs_computer_information_technology": "https://catalog.csun.edu/academics/comp/programs/bs-computer-information-technology/",
}
PROGRAMS_DIR = ROOT / "data" / "raw" / "programs_2026_2027"
MIN_DELAY = DEFAULT_DELAY


def download_programs(session, out_dir, delay=DEFAULT_DELAY, refresh=False, sleep=time.sleep):
    """Fetch each program page once; cached files are reused unless refresh is set."""
    if delay < MIN_DELAY:
        raise ValueError(f"delay {delay} is below the site's crawl delay of {MIN_DELAY} seconds")
    out_dir.mkdir(parents=True, exist_ok=True)
    saved = []
    fetched_any = False
    for name, url in PROGRAM_URLS.items():
        target = out_dir / f"{name}.html"
        if target.exists() and not refresh:
            logger.info("cached: %s", target.name)
            saved.append(target)
            continue
        if fetched_any:
            sleep(delay)
        html = fetch_html(session, url)
        write_atomic(target, html)
        fetched_any = True
        logger.info("saved %s (%d characters)", target.name, len(html))
        saved.append(target)
    return saved


def main(argv=None):
    parser = argparse.ArgumentParser(description="Download CSUN degree-program pages.")
    parser.add_argument("--delay", type=float, default=DEFAULT_DELAY)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--out-dir", type=Path, default=PROGRAMS_DIR)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    session = requests.Session()
    try:
        saved = download_programs(session, args.out_dir, args.delay, args.refresh)
    except (ValueError, requests.RequestException) as exc:
        logger.error("download failed: %s", exc)
        return 1
    for path in saved:
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Parse cached CSUN course pages into structured CatalogCourse records.

Reads the raw HTML saved by scrape_catalog (no network), extracts the
heading, units, requirements sentence and description from each page, and
writes data/catalog_courses.json. Anything unusual is reported as a note
instead of being silently guessed.

Run from the project root:
    python -m src.parse_catalog
    python -m src.parse_catalog --show "COMP 380/L"
"""

import argparse
import logging
import re
from collections import Counter
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Tag
from pydantic import ValidationError

from src.catalog_schema import CATALOG_COURSE_ID_REGEX, CatalogCourse, CatalogData
from src.generate_students import ROOT
from src.scrape_catalog import BASE_URL, CATALOG_YEAR, LISTING_FILENAME, LISTING_URL, RAW_DIR

logger = logging.getLogger(__name__)

DEFAULT_OUTPUT = ROOT / "data" / "catalog_courses.json"

TITLE_PATTERN = re.compile(
    r"^(?P<course_id>[A-Z]{2,4} \d{3}[A-Z0-9,/\-]*)\.\s+(?P<title>.+?)\s*\((?P<units>[^()]*)\)\s*$"
)
COURSE_ID_PATTERN = re.compile(CATALOG_COURSE_ID_REGEX)
FIXED_UNITS = re.compile(r"^\d+(?:\.\d+)?$")
LECTURE_LAB_UNITS = re.compile(r"^(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)$")
RANGE_UNITS = re.compile(r"^(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)$")
CHOICE_UNITS = re.compile(r"^\d+(?:\.\d+)?(?:,\d+(?:\.\d+)?)+$")

KEYWORDS = [
    "Prerequisite", "Corequisite", "Pre/Corequisite", "consent", "standing",
    "Recommended Preparatory", "equivalent", "writing requirement", "GE Basic Skills",
]


class ParseError(ValueError):
    """Raised when a page does not have the structure we expect."""


def clean(text: str) -> str:
    """Collapse all whitespace (including non-breaking spaces) to single spaces."""
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def level_band(number: int) -> str:
    """Tag a course by its number band. This does not decide who may enroll."""
    if number < 300:
        return "lower_division"
    if number < 500:
        return "upper_division"
    if number < 600:
        return "level_500"
    return "level_600"


def parse_units(units_text: str) -> dict[str, object]:
    """Interpret the '(3/1)'-style units text; unknown formats stay unparsed."""
    text = units_text.strip()
    empty = {"lecture_units": None, "lab_units": None, "units_min": None, "units_max": None}

    if FIXED_UNITS.match(text):
        value = float(text)
        return {**empty, "units_kind": "fixed", "units_min": value, "units_max": value}

    match = LECTURE_LAB_UNITS.match(text)
    if match:
        lecture, lab = float(match.group(1)), float(match.group(2))
        return {
            "units_kind": "lecture_lab",
            "lecture_units": lecture,
            "lab_units": lab,
            "units_min": lecture + lab,
            "units_max": lecture + lab,
        }

    match = RANGE_UNITS.match(text)
    if match:
        return {
            **empty,
            "units_kind": "range",
            "units_min": float(match.group(1)),
            "units_max": float(match.group(2)),
        }

    if CHOICE_UNITS.match(text):
        values = [float(v) for v in text.split(",")]
        return {**empty, "units_kind": "choice", "units_min": min(values), "units_max": max(values)}

    return {**empty, "units_kind": "other"}


def extract_course_line(soup: BeautifulSoup) -> str:
    """Find 'COMP 380/L. Title (2/1)' from the 'Course:' heading, falling back to <title>."""
    for heading in soup.find_all(["h1", "h2"]):
        text = clean(heading.get_text())
        if text.startswith("Course:"):
            return clean(text[len("Course:"):])
    if soup.title and soup.title.string:
        return clean(soup.title.string)
    raise ParseError("no 'Course:' heading or <title> found")


def leading_em(paragraph: Tag) -> Tag | None:
    """Return the <em> tag if it is the very first content of the paragraph."""
    for child in paragraph.children:
        if isinstance(child, NavigableString):
            if child.strip():
                return None
            continue
        return child if child.name == "em" else None
    return None


def parse_course_html(
    html: str, url: str, catalog_year: str = CATALOG_YEAR
) -> tuple[CatalogCourse, list[str]]:
    """Parse one course page into (record, notes). Raises ParseError if unusable."""
    notes: list[str] = []
    soup = BeautifulSoup(html, "html.parser")

    course_line = extract_course_line(soup)
    match = TITLE_PATTERN.match(course_line)
    if match is None:
        raise ParseError(f"cannot parse course heading {course_line!r}")
    course_id = match.group("course_id")
    subject, number_text = course_id.split(" ", 1)
    number = int(number_text[:3])
    units_text = match.group("units").strip()

    paragraphs = soup.select(".section-content p")
    if not paragraphs:
        paragraphs = [p for p in soup.find_all("p") if leading_em(p) is not None]

    requirements_text = ""
    referenced: list[str] = []
    parts: list[str] = []
    for index, paragraph in enumerate(paragraphs):
        if index == 0:
            em = leading_em(paragraph)
            if em is not None:
                requirements_text = clean(em.get_text())
                for anchor in em.find_all("a"):
                    link_text = clean(anchor.get_text())
                    if COURSE_ID_PATTERN.match(link_text) and link_text not in referenced:
                        referenced.append(link_text)
                em.extract()
            elif paragraph.find("em") is not None:
                notes.append(f"{course_id}: italic text is not at the start of the paragraph; left in description")
        text = clean(paragraph.get_text())
        if text:
            parts.append(text)

    if not paragraphs:
        notes.append(f"{course_id}: no paragraph found")
    elif len(paragraphs) > 1:
        notes.append(f"{course_id}: {len(paragraphs)} paragraphs; joined into the description")

    units = parse_units(units_text)
    if units["units_kind"] == "other":
        notes.append(f"{course_id}: unrecognized units format {units_text!r}")

    description = " ".join(parts)
    if not description:
        notes.append(f"{course_id}: empty description")

    course = CatalogCourse(
        course_id=course_id,
        subject=subject,
        number=number,
        title=clean(match.group("title")),
        units_text=units_text,
        level_band=level_band(number),
        requirements_text=requirements_text,
        referenced_courses=referenced,
        description=description,
        url=url,
        catalog_year=catalog_year,
        **units,
    )
    return course, notes


def parse_directory(raw_dir: Path) -> tuple[list[CatalogCourse], list[str]]:
    """Parse every cached course page. A bad page is reported, never fatal."""
    files = sorted(p for p in Path(raw_dir).glob("*.html") if p.name != LISTING_FILENAME)
    if not files:
        raise FileNotFoundError(f"No course pages in {raw_dir}. Run: python -m src.scrape_catalog")

    courses: list[CatalogCourse] = []
    issues: list[str] = []
    for path in files:
        url = f"{BASE_URL}/academics/comp/courses/{path.stem}/"
        try:
            course, notes = parse_course_html(path.read_text(encoding="utf-8"), url)
        except (ParseError, ValidationError) as exc:
            reason = " ".join(str(exc).split())[:300]
            issues.append(f"{path.name}: FAILED - {reason}")
            continue
        courses.append(course)
        issues.extend(notes)
    return courses, issues


def summarize(courses: list[CatalogCourse]) -> list[str]:
    """Headline counts that show whether the parse looks sane."""
    with_requirements = [c for c in courses if c.requirements_text]
    keyword_counts = {
        keyword: sum(1 for c in with_requirements if keyword.lower() in c.requirements_text.lower())
        for keyword in KEYWORDS
    }
    return [
        f"Courses parsed: {len(courses)}",
        f"By subject: {dict(Counter(c.subject for c in courses))}",
        f"By level band: {dict(Counter(c.level_band for c in courses))}",
        f"Units formats: {dict(Counter(c.units_kind for c in courses))}",
        f"With requirements text: {len(with_requirements)} | empty description: {sum(1 for c in courses if not c.description)}",
        f"Keyword counts in requirements text: {keyword_counts}",
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse cached catalog pages into catalog_courses.json")
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--show", action="append", help='print one parsed course, e.g. --show "COMP 380/L"')
    parser.add_argument("--all-issues", action="store_true", help="print every note, not just the first 25")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    courses, issues = parse_directory(args.raw_dir)
    for line in summarize(courses):
        logger.info("%s", line)
    empty_descriptions = sum(1 for c in courses if not c.description)
    looks_broken = empty_descriptions > 0.1 * len(courses)
    if looks_broken:
        logger.error(
            "Parse looks broken: %d/%d courses have an empty description. Output NOT written.",
            empty_descriptions, len(courses),
        )
    else:
        data = CatalogData(catalog_year=CATALOG_YEAR, source_url=LISTING_URL, courses=courses)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(data.model_dump_json(indent=2), encoding="utf-8")
        logger.info("Wrote %d courses to %s", len(courses), args.output)

    shown = issues if args.all_issues else issues[:25]
    for note in shown:
        logger.warning("%s", note)
    if len(issues) > len(shown):
        logger.warning("... %d more notes (use --all-issues)", len(issues) - len(shown))

    by_id = {c.course_id: c for c in courses}
    for wanted in args.show or []:
        course = by_id.get(wanted)
        if course is None:
            logger.error("No parsed course with id %r", wanted)
        else:
            print(course.model_dump_json(indent=2))

    failures = [i for i in issues if "FAILED" in i]
    if failures:
        raise SystemExit(f"{len(failures)} pages failed to parse.")
    if looks_broken:
        raise SystemExit("Parse looks broken; see the log above.")


if __name__ == "__main__":
    main()

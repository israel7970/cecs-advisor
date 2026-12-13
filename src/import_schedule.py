"""Import CSUN class-search text into a term file (data/real_schedules/term_YYYY_season.json).

Usage: python -m src.import_schedule --term "Fall 2026" --file data/raw/schedule_text/sample_comp.txt

The text is what you get by selecting and copying the class search results page.
Every section is validated, section counts are checked against the page's own
"( N Sections )" lines, and nothing is written when anything looks wrong.
"""

import argparse
import json
import logging
import re
import sys
from collections import Counter
from pathlib import Path

from pydantic import ValidationError

from src.real_schedule_schema import TERM_PATTERN, ClassSection, Meeting, TermData

LOGGER = logging.getLogger(__name__)

OUTPUT_DIR = Path("data/real_schedules")
HEADER = re.compile(r"^([A-Z]{2,4}) (\d{3}[A-Z]{0,2}) - (.*?) \(\s*([A-Z]{2,4})\s+([\d.]+) Units?\s*\)$")
SECTION_COUNT = re.compile(r"^\(\s*(\d+) Sections?\s*\)$")
COURSE_TOTAL = re.compile(r"^First \d+-\d+ of (\d+)$")
TIME = re.compile(r"^(\d{2}):(\d{2})(am|pm)-(\d{2}):(\d{2})(am|pm)$")
DAY_CODES = {"Mo": "Mon", "Tu": "Tue", "We": "Wed", "Th": "Thu", "Fr": "Fri", "Sa": "Sat", "Su": "Sun"}
BLOCK_END = {"Details", "Close Section List", "View Course Catalog", "GoTo Top of The Page"}


def to_minutes(hour: str, minute: str, meridiem: str) -> int:
    h = int(hour) % 12
    return (h + (12 if meridiem == "pm" else 0)) * 60 + int(minute)


def parse_days(text: str) -> list[str] | None:
    if not text or len(text) % 2:
        return None
    codes = [text[i:i + 2] for i in range(0, len(text), 2)]
    if any(code not in DAY_CODES for code in codes):
        return None
    return [DAY_CODES[code] for code in codes]


def parse_section_block(block: list[str], header: dict, has_online: bool) -> ClassSection:
    expected = 4 + (1 if has_online else 0) + 9
    if len(block) != expected:
        raise ValueError(f"expected {expected} lines in a section block, found {len(block)}")
    sesn, sect, _link, class_number = block[0], block[1], block[2], block[3]
    position = 4
    online_type = ""
    if has_online:
        online_type = block[position]
        position += 1
    seats, status, component, location, days, time, instructor, _cohort, consent = block[position:position + 9]
    if not re.fullmatch(r"\d+", sesn):
        raise ValueError(f"unexpected session value {sesn!r}")
    if component != header["component"]:
        raise ValueError(f"section component {component!r} differs from course header {header['component']!r}")
    if not re.fullmatch(r"\d+", seats):
        raise ValueError(f"unexpected seats value {seats!r}")
    if not instructor:
        raise ValueError("missing instructor")
    meetings: list[Meeting] = []
    arranged = "ARR" in (days, time)
    if not arranged:
        parsed_days = parse_days(days)
        match = TIME.match(time)
        if parsed_days is None or match is None:
            raise ValueError(f"cannot read days/time {days!r} / {time!r}")
        meetings.append(Meeting(
            days=parsed_days,
            start_minute=to_minutes(*match.group(1, 2, 3)),
            end_minute=to_minutes(*match.group(4, 5, 6)),
        ))
    return ClassSection(
        course_id=header["course_id"],
        subject=header["subject"],
        title_abbrev=header["title"],
        component=component,
        units=float(header["units"]),
        section_number=sect,
        class_number=class_number,
        online_type=online_type,
        location=location,
        meetings=meetings,
        time_arranged=arranged,
        seats_available=int(seats),
        status=status,
        instructor=instructor,
        instructor_is_staff=instructor.lower() == "staff",
        consent=consent,
    )


def parse_class_search_text(text: str) -> tuple[list[ClassSection], list[str]]:
    lines = [line.strip() for line in text.splitlines()]
    sections: list[ClassSection] = []
    problems: list[str] = []
    header: dict | None = None
    has_online = False
    expected_count = 0
    seen_in_course = 0
    course_headers = 0
    announced_total: int | None = None

    def close_course() -> None:
        if header is not None and seen_in_course != expected_count:
            problems.append(
                f"{header['course_id']}: page says {expected_count} sections, parsed {seen_in_course}"
            )

    i = 0
    while i < len(lines):
        line = lines[i]
        total = COURSE_TOTAL.match(line)
        if total:
            announced_total = int(total.group(1))
        match = HEADER.match(line)
        if match:
            close_course()
            course_headers += 1
            header = {"subject": match.group(1), "course_id": f"{match.group(1)} {match.group(2)}",
                      "title": match.group(3), "component": match.group(4), "units": match.group(5)}
            expected_count = 0
            seen_in_course = 0
        elif header is not None and SECTION_COUNT.match(line):
            expected_count = int(SECTION_COUNT.match(line).group(1))
        elif header is not None and line.startswith("Detail") and "Class#" in line:
            has_online = "Online Type" in line
        elif header is not None and line == "Details":
            j = i + 1
            block: list[str] = []
            while j < len(lines) and lines[j] not in BLOCK_END:
                block.append(lines[j])
                j += 1
            seen_in_course += 1
            try:
                sections.append(parse_section_block(block, header, has_online))
            except (ValueError, ValidationError) as exc:
                problems.append(f"{header['course_id']} section block starting at line {i + 1}: {exc}")
            i = j
            continue
        i += 1
    close_course()
    if announced_total is not None and announced_total != course_headers:
        problems.append(f"page announces {announced_total} courses but {course_headers} were parsed (incomplete copy?)")
    if not sections:
        problems.append("no sections found; was the full results page copied with sections expanded?")
    return sections, problems


def term_filename(term: str) -> str:
    season, year = term.split()
    return f"term_{year}_{season.lower()}.json"


def build_term(term: str, files: list[Path]) -> tuple[TermData | None, list[str]]:
    all_sections: dict[str, ClassSection] = {}
    problems: list[str] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            problems.append(f"cannot read {path}: {exc}")
            continue
        sections, file_problems = parse_class_search_text(text)
        problems.extend(f"{path.name}: {p}" for p in file_problems)
        for section in sections:
            all_sections.setdefault(section.class_number, section)
    if problems:
        return None, problems
    try:
        data = TermData(term=term, source="CSUN class search (copied text)", sections=list(all_sections.values()))
    except ValidationError as exc:
        return None, [str(exc)]
    return data, []


def summarize(data: TermData) -> list[str]:
    by_component = Counter(s.component for s in data.sections)
    courses = {s.course_id for s in data.sections}
    arranged = sum(1 for s in data.sections if s.time_arranged)
    staff = sum(1 for s in data.sections if s.instructor_is_staff)
    delivery = Counter(s.online_type or "in person / unspecified" for s in data.sections)
    return [
        f"Term: {data.term}",
        f"Sections: {len(data.sections)} across {len(courses)} course entries",
        "By component: " + ", ".join(f"{k} {v}" for k, v in sorted(by_component.items())),
        f"Time arranged (no fixed meeting): {arranged}",
        f"Instructor listed as Staff: {staff}",
        "Online type: " + ", ".join(f"{k} {v}" for k, v in sorted(delivery.items())),
    ]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Import copied CSUN class search text for one term.")
    parser.add_argument("--term", required=True, help='for example "Fall 2026"')
    parser.add_argument("--file", type=Path, nargs="+", required=True)
    parser.add_argument("--out-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if not re.match(TERM_PATTERN, args.term):
        print(f'term must look like "Fall 2026" (Fall, Spring, Summer or Winter plus a year); got {args.term!r}', file=sys.stderr)
        return 2
    data, problems = build_term(args.term, args.file)
    if data is None:
        print(f"{len(problems)} problem(s); nothing was written:", file=sys.stderr)
        for problem in problems[:40]:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    args.out_dir.mkdir(parents=True, exist_ok=True)
    target = args.out_dir / term_filename(args.term)
    temp = target.with_suffix(".json.part")
    temp.write_text(json.dumps(json.loads(data.model_dump_json()), indent=1, ensure_ascii=False), encoding="utf-8")
    temp.replace(target)
    print("\n".join(summarize(data)))
    print(f"Wrote {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

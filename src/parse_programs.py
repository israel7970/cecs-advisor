"""Parse CSUN CECS degree program HTML pages into structured requirements JSON."""

from __future__ import annotations

import argparse
import logging
import re
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Tag
from pydantic import BaseModel, ConfigDict, Field, ValidationError

LOGGER = logging.getLogger(__name__)

PROGRAM_FILES: dict[str, Path] = {
    "bs_computer_science": Path("data/raw/programs_2026_2027/bs_computer_science.html"),
    "bs_computer_information_technology": Path(
        "data/raw/programs_2026_2027/bs_computer_information_technology.html"
    ),
}

COURSE_CODE_RE = re.compile(r"\b([A-Z]{2,4}\s+\d{3}[A-Z]?(?:/L)?)\b")
UNITS_IN_HEADING_RE = re.compile(r"\((\d+(?:-\d+)?)\s*units?\)", re.IGNORECASE)
TOTAL_HEADING_PREFIXES = (
    "total units in the major",
    "general education units",
    "campus requirement units",
    "additional units",
    "total units required for the b.s. degree",
)


class StrictModel(BaseModel):
    """Base schema rejecting extra fields and stripping surrounding whitespace."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CourseOptionGroup(StrictModel):
    """Represents a requirement line or choice set with alternative course lists."""

    sub_heading: str | None = None
    alternatives: list[list[str]] = Field(default_factory=list)
    raw_lines: list[str] = Field(default_factory=list)


class ProgramRequirementSection(StrictModel):
    """Represents a numbered requirement section such as Lower Division or GE."""

    heading: str
    stated_units: str | None = None
    policy_notes: list[str] = Field(default_factory=list)
    course_groups: list[CourseOptionGroup] = Field(default_factory=list)
    numbered_options: list[str] = Field(default_factory=list)


class ParsedProgramRequirements(StrictModel):
    """Structured degree requirements for one academic program."""

    program_key: str
    program_title: str
    overview: str = ""
    grade_requirements: list[str] = Field(default_factory=list)
    sections: list[ProgramRequirementSection] = Field(default_factory=list)
    footnotes: list[str] = Field(default_factory=list)
    summary_totals: dict[str, str] = Field(default_factory=dict)
    unparsed_lines: list[str] = Field(default_factory=list)


class ProgramRequirementsOutput(StrictModel):
    """Top-level validated output written to data/program_requirements.json."""

    catalog_year: str = "2026-2027"
    programs: list[ParsedProgramRequirements]


def extract_lines_with_br(tag: Tag) -> list[str]:
    """Return normalized non-empty lines inside tag, splitting on <br> elements."""
    buckets: list[list[str]] = [[]]
    for node in tag.descendants:
        if isinstance(node, NavigableString):
            buckets[-1].append(str(node))
        elif isinstance(node, Tag) and node.name == "br":
            buckets.append([])

    lines: list[str] = []
    for bucket in buckets:
        text = " ".join("".join(bucket).split()).strip()
        if text:
            lines.append(text)
    return lines


def extract_course_codes(text: str) -> list[str]:
    """Extract unique course codes in order of appearance."""
    seen: set[str] = set()
    codes: list[str] = []
    for match in COURSE_CODE_RE.findall(text):
        normalized = " ".join(match.split())
        if normalized not in seen:
            seen.add(normalized)
            codes.append(normalized)
    return codes


def build_alternatives(lines: list[str]) -> list[list[str]]:
    """Parse lines containing 'or ...' or lab pairs into alternative course lists."""
    alternatives: list[list[str]] = []
    current_group: list[str] = []

    for line in lines:
        codes = extract_course_codes(line)
        if not codes:
            continue
        is_or_branch = bool(re.match(r"^\*?or\b", line.strip(), flags=re.IGNORECASE))
        if is_or_branch:
            if current_group:
                alternatives.append(current_group)
            current_group = codes
        elif len(lines) > 1 and current_group:
            alternatives.append(current_group)
            current_group = codes
        else:
            current_group.extend(codes)

    if current_group:
        alternatives.append(current_group)

    return alternatives


def _infer_program_title(soup: BeautifulSoup, fallback_key: str) -> str:
    """Extract program title from h1 or first h2."""
    h1 = soup.find("h1")
    if h1:
        title = " ".join(h1.get_text(" ", strip=True).split())
        if title:
            return title
    for h2 in soup.find_all("h2"):
        title = " ".join(h2.get_text(" ", strip=True).split())
        if title and title != "Program Requirements":
            return title
    return fallback_key.replace("_", " ").title()


def parse_program_html(html: str, program_key: str) -> ParsedProgramRequirements:
    """Parse a degree program HTML page into a validated ParsedProgramRequirements model."""
    if not html or not html.strip():
        raise ValueError(f"HTML input is empty for program '{program_key}'.")

    soup = BeautifulSoup(html, "html.parser")
    program_title = _infer_program_title(soup, program_key)

    start_h2 = next(
        (h for h in soup.find_all("h2") if " ".join(h.get_text().split()) == "Program Requirements"),
        None,
    )
    if start_h2 is None:
        raise ValueError(f"Missing 'Program Requirements' h2 in '{program_key}'.")

    overview_lines: list[str] = []
    grade_requirements: list[str] = []
    sections: list[ProgramRequirementSection] = []
    footnotes: list[str] = []
    summary_totals: dict[str, str] = {}
    unparsed_lines: list[str] = []

    mode = "overview"
    current_section: ProgramRequirementSection | None = None
    pending_sub_heading: str | None = None

    def start_section(heading_text: str) -> ProgramRequirementSection:
        nonlocal current_section, pending_sub_heading
        pending_sub_heading = None
        match = UNITS_IN_HEADING_RE.search(heading_text)
        sec = ProgramRequirementSection(
            heading=heading_text,
            stated_units=match.group(1) if match else None,
        )
        sections.append(sec)
        current_section = sec
        return sec

    for el in start_h2.find_all_next(["h2", "h3", "h4", "p", "ol", "ul", "li", "div"]):
        if el.name == "h2" and el is not start_h2:
            break
        if el.name == "div" and "spacey" not in (el.get("class") or []):
            continue
        if el.name in ("ul", "ol"):
            continue
        if el.name == "li" and el.find_parent(["ul", "ol"]) is None:
            continue

        lines = extract_lines_with_br(el)
        if not lines:
            continue
        joined = " ".join(lines)

        if el.name == "h3":
            if joined == "Laptop Requirement":
                mode = "laptop"
                current_section = None
                pending_sub_heading = None
                continue
            if joined == "Special Grade Requirements":
                mode = "grades"
                current_section = None
                pending_sub_heading = None
                continue
            mode = "section"
            start_section(joined)
            continue

        if el.name == "h4":
            lower_joined = joined.lower()
            if ":" in joined and any(lower_joined.startswith(p) for p in TOTAL_HEADING_PREFIXES):
                key, val = joined.split(":", 1)
                summary_totals[key.strip()] = val.strip()
                mode = "totals"
                current_section = None
                pending_sub_heading = None
                continue
            if mode == "section" and current_section is not None:
                pending_sub_heading = joined
            else:
                unparsed_lines.append(f"h4: {joined}")
            continue

        if el.name == "li":
            if current_section is not None:
                current_section.numbered_options.append(joined)
            else:
                unparsed_lines.append(f"li: {joined}")
            continue

        if el.name == "div":
            continue

        if mode == "overview":
            overview_lines.append(joined)
        elif mode == "laptop":
            continue
        elif mode == "grades":
            grade_requirements.append(joined)
        elif mode == "totals":
            unparsed_lines.append(f"totals: {joined}")
        elif mode == "section" and current_section is not None:
            if joined.startswith("*"):
                footnotes.append(joined)
                continue
            codes = extract_course_codes(joined)
            if codes and (
                pending_sub_heading is not None
                or len(lines) > 1
                or re.search(r"\bor\b", joined, flags=re.IGNORECASE)
            ):
                current_section.course_groups.append(
                    CourseOptionGroup(
                        sub_heading=pending_sub_heading,
                        alternatives=build_alternatives(lines),
                        raw_lines=lines,
                    )
                )
                pending_sub_heading = None
            elif codes:
                current_section.course_groups.append(
                    CourseOptionGroup(
                        sub_heading=None,
                        alternatives=[[c] for c in codes],
                        raw_lines=lines,
                    )
                )
            else:
                current_section.policy_notes.append(joined)
        else:
            unparsed_lines.append(f"{el.name}: {joined}")

    return ParsedProgramRequirements(
        program_key=program_key,
        program_title=program_title,
        overview=" ".join(overview_lines),
        grade_requirements=grade_requirements,
        sections=sections,
        footnotes=footnotes,
        summary_totals=summary_totals,
        unparsed_lines=unparsed_lines,
    )


def parse_all_programs(file_map: dict[str, Path]) -> ProgramRequirementsOutput:
    """Parse all configured program HTML files and log any unparsed lines."""
    parsed: list[ParsedProgramRequirements] = []
    for key, path in file_map.items():
        if not path.exists():
            raise FileNotFoundError(f"Program HTML file not found: {path}")
        html = path.read_text(encoding="utf-8")
        prog = parse_program_html(html=html, program_key=key)
        parsed.append(prog)
        if prog.unparsed_lines:
            LOGGER.warning(
                "Program '%s' has %d unparsed lines: %s",
                key,
                len(prog.unparsed_lines),
                prog.unparsed_lines,
            )
        else:
            LOGGER.info(
                "Program '%s' parsed with %d sections and 0 unparsed lines.",
                key,
                len(prog.sections),
            )
    return ProgramRequirementsOutput(programs=parsed)


def main() -> None:
    """CLI entrypoint for parsing CS and CIT degree requirement HTML files."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    parser = argparse.ArgumentParser(
        description="Parse CSUN CS and CIT program requirement HTML pages."
    )
    parser.add_argument("--cs-path", type=Path, default=PROGRAM_FILES["bs_computer_science"])
    parser.add_argument(
        "--cit-path", type=Path, default=PROGRAM_FILES["bs_computer_information_technology"]
    )
    parser.add_argument("--output", type=Path, default=Path("data/program_requirements.json"))
    args = parser.parse_args()

    try:
        result = parse_all_programs(
            {
                "bs_computer_science": args.cs_path,
                "bs_computer_information_technology": args.cit_path,
            }
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        LOGGER.info("Wrote %s", args.output)
    except (OSError, FileNotFoundError, ValidationError, ValueError) as exc:
        LOGGER.error("Failed parsing program requirements: %s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()

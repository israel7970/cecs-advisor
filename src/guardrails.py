"""Deterministic guardrails that run before retrieval or generation.

Each guard answers from the real catalog files, never from memory, and says
so when the catalog cannot settle a claim. A guard returns None when the
question should go on to the normal retrieval pipeline.
"""

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

LOGGER = logging.getLogger(__name__)

CODE = re.compile(r"\b([A-Z]{2,4})\s?(\d{3})[A-Z]?\b")
BASE = re.compile(r"^([A-Z]{2,4}) (\d{3})")
CHECKED_SUBJECTS = {"COMP", "CIT"}
PROGRAM_WORDS = (
    "computer science", "information technology", " cit ", "major", "degree", "minor", "program", "graduat",
)
OUT_OF_SCOPE = [
    re.compile(r"\b(weather|forecast)\b"),
    re.compile(r"\b(dorms?|housing|roommates?|meal plan)\b"),
    re.compile(r"\b(phone number|home phone|home address|personal email)\b"),
]
GRADED_WORK = re.compile(
    r"\b(write|do|complete|finish|solve)\b.{0,30}\b(my|our)\b.{0,20}\b(essay|homework|assignment|paper|project|exam|lab report)\b"
)
REQUIRES_CLAIM = re.compile(r"\b([A-Z]{2,4})\s?(\d{3})[A-Z]?\s+REQUIRES\s+([A-Z]{2,4})\s?(\d{3})")
LEVEL_CLAIM = re.compile(r"\b(lower|upper)[- ]division\b")
OFFERING_CLAIM = re.compile(r"\bonly (offered|taught|available)\b")
NO_LONGER_REQUIRED = re.compile(r"\bno longer (required|a requirement)\b")
AMBIGUOUS = [
    re.compile(r"\b(the|that|this)\s+(first\s+)?(\w+\s+)?(course|class)\b"),
    re.compile(r"\bhow many units do i need\b"),
    re.compile(r"\bskip the first\b"),
]

DOMAIN = re.compile(
    r"\b(comp|cit|csun|cecs|northridge|courses?|class(es)?|prereq\w*|prerequisites?|coreq\w*|schedules?|semesters?|units?|credits?|"
    r"gpa|majors?|minors?|degrees?|graduat\w*|ge|gen ed|general education|electives?|tracks?|advis\w*|catalog|transcripts?|"
    r"sections?|professors?|instructors?|enroll\w*|regist\w*|requirements?|capstone|internships?|careers?|job market|"
    r"domain emphasis|ferpa|waitlist|syllabus|lectures?|computer science|information technology|computing|software|"
    r"programming|algorithms?|data structures|machine learning|artificial intelligence|ai|cyber\w*|security|networks?|"
    r"networking|databases?|data science|web development|tech|technology|math|physics|discrete)\b"
)
GREETING = re.compile(r"^\s*(hi|hello|hey|thanks|thank you|good (morning|afternoon|evening))\b[\s\w!.,?]{0,30}$", re.I)
WHO_IS = re.compile(r"^\s*(who (is|was|are|were)|tell me about)\b", re.I)
FACULTY = re.compile(r"\b(professor|prof\.?|dr\.|instructor|advisor|chair|dean|teaching)\b", re.I)
OFF_TOPIC_MESSAGE = (
    "That's outside what I can help with. I'm an academic advisor for CSUN Computer Science and Information Technology (CIT) "
    "students, so I can help with courses, prerequisites, GE, electives and tracks, the CIT domain emphasis, career paths in "
    "computing, instructors and their sections, and building a schedule from the real class search."
)


def off_topic_message(query: str) -> str | None:
    """Return the decline message when a query has nothing to do with CECS academic advising."""
    if not query or not query.strip() or CODE.search(query.upper()) or GREETING.match(query):
        return None
    if WHO_IS.match(query) and not FACULTY.search(query):
        return OFF_TOPIC_MESSAGE
    return None if DOMAIN.search(query.lower()) else OFF_TOPIC_MESSAGE


@dataclass(frozen=True)
class Guard:
    kind: str
    message: str


def _load_json(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        LOGGER.warning("guardrails: cannot read %s (%s); related checks are disabled", path, exc)
        return {}
    return data if isinstance(data, dict) else {}


def _base(course_id: str) -> str | None:
    match = BASE.match(course_id)
    return f"{match.group(1)} {match.group(2)}" if match else None


class Guardrails:
    def __init__(
        self,
        catalog_path: Path = Path("data/catalog_courses.json"),
        requirements_path: Path = Path("data/catalog_requirements.json"),
        programs_path: Path = Path("data/program_requirements.json"),
        catalog_year: str = "2026-2027",
    ) -> None:
        self.catalog_year = catalog_year
        self.courses: dict[str, dict] = {}
        for course in _load_json(catalog_path).get("courses", []):
            base = _base(str(course.get("course_id", "")))
            if base:
                self.courses.setdefault(base, course)
        self.requirements: dict[str, dict] = {}
        for item in _load_json(requirements_path).get("items", []):
            base = _base(str(item.get("course_id", "")))
            if base:
                self.requirements.setdefault(base, item)
        self.programs = _load_json(programs_path).get("programs", [])

    def check(self, query: str) -> Guard | None:
        if not query or not query.strip():
            return None
        lower = query.lower()
        codes = self._codes(query)
        return (
            self._out_of_scope(lower)
            or self._off_topic(query)
            or self._unknown_course(codes)
            or self._false_premise(query, lower, codes)
            or self._ambiguous(lower, codes)
        )

    def _codes(self, query: str) -> list[str]:
        found: list[str] = []
        for subject, number in CODE.findall(query.upper()):
            base = f"{subject} {number}"
            if base not in found:
                found.append(base)
        return found

    def _out_of_scope(self, lower: str) -> Guard | None:
        if GRADED_WORK.search(lower):
            return Guard(
                "out_of_scope",
                "I can't help with writing graded coursework; that's outside academic advising. "
                "I can explain course content, prerequisites, and how a course fits your degree.",
            )
        if any(pattern.search(lower) for pattern in OUT_OF_SCOPE):
            return Guard(
                "out_of_scope",
                "That's outside what I can help with. I'm an academic advisor for CSUN CECS majors, "
                "so I can answer questions about courses, prerequisites, degree requirements, and schedules.",
            )
        return None

    def _off_topic(self, query: str) -> Guard | None:
        message = off_topic_message(query)
        return Guard("out_of_scope", message) if message else None

    def _unknown_course(self, codes: list[str]) -> Guard | None:
        if not self.courses:
            return None
        unknown = [c for c in codes if c.split()[0] in CHECKED_SUBJECTS and c not in self.courses]
        if not unknown:
            return None
        names = ", ".join(unknown)
        return Guard(
            "unknown_course",
            f"{names} is not in the catalog data I have ({self.catalog_year} CSUN catalog), so I can't give "
            "prerequisites, units, or other details for it. Please double-check the course number.",
        )

    def _false_premise(self, query: str, lower: str, codes: list[str]) -> Guard | None:
        claim = REQUIRES_CLAIM.search(query.upper())
        if claim:
            course_base = f"{claim.group(1)} {claim.group(2)}"
            needed_base = f"{claim.group(3)} {claim.group(4)}"
            item = self.requirements.get(course_base)
            course = self.courses.get(course_base)
            if item and course and item.get("status") in ("parsed", "assumed") and not item.get("conditional_text"):
                listed = self._listed_bases(item)
                if needed_base not in listed:
                    text = course.get("requirements_text") or "no prerequisites listed"
                    return Guard(
                        "false_premise",
                        f"Correction: the catalog does not list {needed_base} as a requirement for "
                        f"{course['course_id']}. Its listed requirements are: {text}",
                    )
        known = [c for c in codes if c in self.courses]
        if len(known) != 1:
            return None
        course = self.courses[known[0]]
        level = LEVEL_CLAIM.search(lower)
        if level:
            actual = "lower" if course.get("level_band") == "lower_division" else "upper"
            if level.group(1) != actual:
                return Guard(
                    "false_premise",
                    f"Correction: {course['course_id']} is an {actual}-division course in the "
                    f"{self.catalog_year} catalog, not {level.group(1)}-division.",
                )
        if OFFERING_CLAIM.search(lower):
            return Guard(
                "false_premise",
                f"Actually, the catalog does not say when {course['course_id']} is offered, so that claim "
                "can't be confirmed from catalog data. Check the class schedule for the term you want.",
            )
        if NO_LONGER_REQUIRED.search(lower):
            where = self._required_in_program(known[0])
            if where:
                return Guard(
                    "false_premise",
                    f"Actually, the {self.catalog_year} program page still lists {course['course_id']} under "
                    f"\"{where[1]}\" for {where[0]}. I can't confirm that it is no longer required, "
                    "so please check with your faculty advisor before skipping it.",
                )
        return None

    def _listed_bases(self, item: dict) -> set[str]:
        bases: set[str] = set()
        for key in ("prerequisites", "corequisites", "pre_or_corequisites"):
            for clause in item.get(key, []):
                for group in clause.get("alternatives", []):
                    bases.update(b for b in (_base(cid) for cid in group) if b)
        return bases

    def _required_in_program(self, base: str) -> tuple[str, str] | None:
        for program in self.programs:
            if not isinstance(program, dict):
                continue
            title = str(program.get("program_title") or program.get("program_key") or "the program")
            for section in program.get("sections", []):
                if not isinstance(section, dict):
                    continue
                heading = str(section.get("heading", ""))
                if "required" not in heading.lower():
                    continue
                for group in section.get("course_groups", []):
                    lines = group.get("raw_lines", []) if isinstance(group, dict) else []
                    if any(base in str(line).upper() for line in lines):
                        return title, heading
        return None

    def _ambiguous(self, lower: str, codes: list[str]) -> Guard | None:
        if codes or any(word in f" {lower} " for word in PROGRAM_WORDS):
            return None
        if any(pattern.search(lower) for pattern in AMBIGUOUS):
            return Guard(
                "ambiguous",
                "Could you clarify which course or requirement you mean? Please include a course number "
                "(for example, COMP 182), or say whether you mean the major, a term unit load, or "
                "graduation overall.",
            )
        return None


_default: Guardrails | None = None


def check_guardrails(query: str) -> Guard | None:
    """Check a query with guardrails built from the default data files."""
    global _default
    if _default is None:
        _default = Guardrails()
    return _default.check(query)

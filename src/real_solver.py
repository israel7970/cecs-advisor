"""Schedule solver over real class-search sections.

A course is one bundle: a lecture section plus the lab section with the same
section number (when the course has a lab). Bundles are chosen by backtracking
so that no two chosen meetings ever overlap; the result is re-verified
independently before it is returned.
"""

import json
import logging
import re
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

from src.interlock import eligibility_from_requirements, load_requirements, norm
from src.real_schedule_schema import ClassSection, TermData

LOGGER = logging.getLogger(__name__)
REAL_DIR = Path("data/real_schedules")


@dataclass(frozen=True)
class Preferences:
    avoid_days: tuple[str, ...] = ()
    earliest_minute: int | None = None
    latest_minute: int | None = None
    include_closed: bool = False
    prefer_named_instructor: bool = False
    prefer_async: bool = False


@dataclass
class Bundle:
    course_id: str
    sections: list[ClassSection]

    @property
    def units(self) -> float:
        return sum(s.units for s in self.sections)

    @property
    def meetings(self) -> list[tuple[str, int, int]]:
        return [(d, m.start_minute, m.end_minute) for s in self.sections for m in s.meetings for d in m.days]


@dataclass
class ScheduleResult:
    term: str
    bundles: list[Bundle] = field(default_factory=list)
    unscheduled: dict[str, str] = field(default_factory=dict)

    @property
    def total_units(self) -> float:
        return sum(b.units for b in self.bundles)


def term_path(term: str, directory: Path = REAL_DIR) -> Path:
    season, year = term.split()
    return directory / f"term_{year}_{season.lower()}.json"


def available_terms(directory: Path = REAL_DIR) -> list[str]:
    terms = []
    for path in sorted(Path(directory).glob("term_*.json")):
        try:
            terms.append(json.loads(path.read_text(encoding="utf-8"))["term"])
        except (OSError, ValueError, KeyError):
            LOGGER.warning("skipping unreadable term file %s", path)
    return terms


def load_term(term: str, directory: Path = REAL_DIR) -> TermData | None:
    path = term_path(term, directory)
    if not path.exists():
        return None
    return TermData.model_validate_json(path.read_text(encoding="utf-8"))


def base_id(course_id: str) -> str:
    match = re.match(r"^([A-Z]{2,4}) (\d{3})", course_id.upper().replace("/L", ""))
    return f"{match.group(1)} {match.group(2)}" if match else course_id.upper()


def build_bundles(data: TermData, course: str, prefs: Preferences) -> list[Bundle]:
    base = base_id(course)
    lectures = [s for s in data.sections if s.course_id == base]
    labs: dict[str, list[ClassSection]] = {}
    for s in data.sections:
        if s.course_id == base + "L" and s.component == "LAB":
            labs.setdefault(s.section_number, []).append(s)
    has_lab_course = any(s.course_id == base + "L" for s in data.sections)
    bundles = []
    for lec in lectures:
        parts = [lec]
        if has_lab_course:
            matching = labs.get(lec.section_number)
            if not matching:
                continue
            parts.append(matching[0])
        if any(not _allowed(m, prefs) for m in [Bundle(base, parts)]):
            continue
        if not prefs.include_closed and any(p.status != "Open" or p.seats_available <= 0 for p in parts):
            continue
        bundles.append(Bundle(base, parts))
    return bundles


def _allowed(bundle: "Bundle", prefs: Preferences) -> bool:
    """Hard limits: avoided days and the earliest/latest times are never violated."""
    for day, start, end in bundle.meetings:
        if day in prefs.avoid_days:
            return False
        if prefs.earliest_minute is not None and start < prefs.earliest_minute:
            return False
        if prefs.latest_minute is not None and end > prefs.latest_minute:
            return False
    return True


def _overlap(a: tuple[str, int, int], b: tuple[str, int, int]) -> bool:
    return a[0] == b[0] and a[1] < b[2] and b[1] < a[2]


def _conflicts(x: Bundle, y: Bundle) -> bool:
    return any(_overlap(m, n) for m in x.meetings for n in y.meetings)


def _score(bundle: Bundle, prefs: Preferences) -> float:
    score = 0.0
    for day, start, end in bundle.meetings:
        if day in prefs.avoid_days:
            score -= 10
        if prefs.earliest_minute is not None and start < prefs.earliest_minute:
            score -= 5
        if prefs.latest_minute is not None and end > prefs.latest_minute:
            score -= 5
    if prefs.prefer_named_instructor and all(s.instructor_is_staff for s in bundle.sections):
        score -= 2
    if prefs.prefer_async and not bundle.meetings:
        score += 3
    return score


def verify_no_overlap(bundles: list[Bundle]) -> bool:
    meetings = [m for b in bundles for m in b.meetings]
    return not any(_overlap(m, n) for m, n in combinations(meetings, 2))


def planned_prereq_conflict(course: str, requested: list[str], completed: set[str] | None) -> str | None:
    """Without a transcript, block a course whose every prerequisite route needs another course chosen for the same term."""
    if completed is not None:
        return None
    item = load_requirements().get(norm(course))
    if not item:
        return None
    others = {norm(r) for r in requested} - {norm(course)}
    for clause in item.get("prerequisites", []):
        if clause.get("kind") != "courses":
            continue
        groups = clause.get("alternatives", [])
        if groups and all(any(norm(c) in others for c in group) for group in groups):
            needed = next(norm(c) for c in groups[0] if norm(c) in others)
            return (f"{course} requires {needed} as a prerequisite, and you also chose {needed} for this term. "
                    f"Prerequisites must be finished before the term starts, so take {needed} first and {course} in a later term.")
    return None


def solve(data: TermData, courses: list[str], prefs: Preferences = Preferences(),
          completed: set[str] | None = None, max_units: float | None = None) -> ScheduleResult:
    """Build a schedule. When `completed` is given, prerequisites are enforced for each course."""
    result = ScheduleResult(term=data.term)
    options: dict[str, list[Bundle]] = {}
    requested = list(dict.fromkeys(base_id(c) for c in courses))
    for course in requested:
        chain = planned_prereq_conflict(course, requested, completed)
        if chain:
            result.unscheduled[course] = chain
            continue
        if completed is not None and course in {base_id(c) for c in completed}:
            result.unscheduled[course] = "already on your transcript (completed or in progress)"
            continue
        if completed is not None:
            verdict = eligibility_from_requirements(course, completed, set(requested))
            if verdict is not None and not verdict[0]:
                result.unscheduled[course] = verdict[1]
                continue
        found = build_bundles(data, course, prefs)
        if found:
            options[course] = sorted(found, key=lambda b: -_score(b, prefs))
        else:
            offered = any(s.course_id in (course, course + "L") for s in data.sections)
            result.unscheduled[course] = (
                "no section fits your limits (days or times you avoid, or every section is full or closed)" if offered
                else f"not offered in {data.term} class search data"
            )

    order = sorted(options, key=lambda c: len(options[c]))
    best: list[Bundle] = []
    best_score = float("-inf")

    def search(index: int, chosen: list[Bundle], score: float) -> None:
        nonlocal best, best_score
        if index == len(order):
            if (len(chosen), score) > (len(best), best_score):
                best, best_score = list(chosen), score
            return
        for bundle in options[order[index]]:
            within_cap = max_units is None or sum(b.units for b in chosen) + bundle.units <= max_units
            if within_cap and all(not _conflicts(bundle, other) for other in chosen):
                chosen.append(bundle)
                search(index + 1, chosen, score + _score(bundle, prefs))
                chosen.pop()
        if len(chosen) + (len(order) - index - 1) >= len(best):
            search(index + 1, chosen, score)

    search(0, [], 0.0)
    assert verify_no_overlap(best), "solver produced overlapping meetings"
    chosen_ids = {b.course_id for b in best}
    for course in order:
        if course not in chosen_ids:
            result.unscheduled[course] = (
                f"it would exceed your maximum of {max_units:g} units, or every section conflicts with the other selected courses"
                if max_units is not None else "every section conflicts with the other selected courses")
    result.bundles = sorted(best, key=lambda b: b.course_id)
    return result


def describe(result: ScheduleResult) -> str:
    lines = [f"Schedule for {result.term} ({result.total_units:g} units)"]
    for b in result.bundles:
        for s in b.sections:
            when = ", ".join(
                f"{''.join(d[:2] for d in m.days)} {m.start_minute // 60:02d}:{m.start_minute % 60:02d}-{m.end_minute // 60:02d}:{m.end_minute % 60:02d}"
                for m in s.meetings) or "Asynchronous (time arranged)"
            who = "Staff (instructor not yet released)" if s.instructor_is_staff else s.instructor
            lines.append(f"  {s.course_id} sec {s.section_number} class# {s.class_number} | {when} | {who} | {s.location}")
    for course, why in result.unscheduled.items():
        lines.append(f"  Could not schedule {course}: {why}")
    return "\n".join(lines)

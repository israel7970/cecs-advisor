"""Module B: Term-agnostic schedule loader, prerequisite interlock, and 0%-overlap solver."""

from __future__ import annotations

import argparse
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.schemas import (
    Course,
    Day,
    GRADE_POINTS,
    Grade,
    Section,
    StudentProfile,
    TermSchedule,
    minutes_to_hhmm,
)

from src.interlock import eligibility_from_requirements, resolve_course_id

LOGGER = logging.getLogger(__name__)

DAYS_ORDER: list[Day] = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
DAY_TO_INDEX: dict[Day, int] = {d: i for i, d in enumerate(DAYS_ORDER)}


@dataclass(frozen=True)
class ScheduledSection:
    """A chosen section together with its inferred or catalog unit count."""

    section: Section
    units: float


@dataclass
class ScheduleSolution:
    """Result returned by the deterministic schedule solver."""

    term: str
    selected: list[ScheduledSection] = field(default_factory=list)
    total_units: float = 0.0
    score: float = 0.0
    blocked_courses: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def has_any_time_overlap(self) -> bool:
        """Verify directly across all selected synchronous sections that overlap is zero."""
        sync_sections = [s.section for s in self.selected if not s.section.asynchronous]
        for i in range(len(sync_sections)):
            for j in range(i + 1, len(sync_sections)):
                if sections_overlap(sync_sections[i], sync_sections[j]):
                    return True
        return False


def sections_overlap(a: Section, b: Section) -> bool:
    """Return True iff two sections share a meeting day and overlapping time window."""
    if a.asynchronous or b.asynchronous:
        return False
    if a.start_minute is None or a.end_minute is None or b.start_minute is None or b.end_minute is None:
        return False
    shared_days = set(a.days).intersection(b.days)
    if not shared_days:
        return False
    return a.start_minute < b.end_minute and b.start_minute < a.end_minute


class TimeBlockMatrix:
    """Tracks occupied minute intervals per day to enforce 0% schedule overlap."""

    def __init__(self) -> None:
        self._occupied: dict[Day, list[tuple[int, int]]] = {d: [] for d in DAYS_ORDER}

    def can_place(self, section: Section) -> bool:
        """Return True if section does not overlap any already-placed interval."""
        if section.asynchronous:
            return True
        if section.start_minute is None or section.end_minute is None:
            return False
        for day in section.days:
            for start, end in self._occupied[day]:
                if section.start_minute < end and start < section.end_minute:
                    return False
        return True

    def place(self, section: Section) -> None:
        """Add a non-overlapping synchronous section's intervals into the matrix."""
        if not self.can_place(section):
            raise ValueError(f"Section {section.section_id} overlaps an existing block.")
        if section.asynchronous or section.start_minute is None or section.end_minute is None:
            return
        for day in section.days:
            self._occupied[day].append((section.start_minute, section.end_minute))

    def remove(self, section: Section) -> None:
        """Remove a previously placed section during backtracking search."""
        if section.asynchronous or section.start_minute is None or section.end_minute is None:
            return
        interval = (section.start_minute, section.end_minute)
        for day in section.days:
            if interval in self._occupied[day]:
                self._occupied[day].remove(interval)


def load_term_schedule(schedule_path: Path) -> TermSchedule:
    """Load and validate a term schedule JSON file (schedules/term_YYYY_SEASON.json)."""
    if not schedule_path.exists():
        raise FileNotFoundError(f"Schedule file not found: {schedule_path}")
    raw = json.loads(schedule_path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        return TermSchedule.model_validate(raw)
    raise ValueError(f"Expected JSON object in schedule file: {schedule_path}")


def infer_course_units(course_id: str, catalog_course: dict[str, Any] | None) -> float:
    """Infer course units from catalog record or standard CSUN naming conventions."""
    if catalog_course:
        raw_units = catalog_course.get("units")
        if isinstance(raw_units, (int, float)) and raw_units > 0:
            return float(raw_units)
        if isinstance(raw_units, str):
            nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", raw_units)]
            if nums:
                return sum(nums)
        units_text = str(catalog_course.get("units_text") or "")
        if units_text:
            if "/" in units_text:
                parts = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", units_text)]
                if parts:
                    return sum(parts)
            nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", units_text)]
            if nums:
                return nums[0]
    return 1.0 if course_id.endswith("L") else 3.0


def _extract_prereq_groups(
    course_id: str, catalog_course: dict[str, Any] | None
) -> tuple[list[list[str]], list[str], Grade]:
    """Extract AND-of-ORs prerequisite groups, corequisites, and min grade from catalog data."""
    if not catalog_course:
        return [], [], "C-"

    min_grade_raw = catalog_course.get("min_prereq_grade", "C-")
    min_grade: Grade = min_grade_raw if min_grade_raw in GRADE_POINTS else "C-"

    raw_prereqs = catalog_course.get("prerequisites")
    prereq_groups: list[list[str]] = []
    if isinstance(raw_prereqs, list) and raw_prereqs:
        if all(isinstance(g, list) for g in raw_prereqs):
            prereq_groups = [[str(c).strip() for c in g if str(c).strip()] for g in raw_prereqs if g]
        elif all(isinstance(c, str) for c in raw_prereqs):
            prereq_groups = [[str(c).strip()] for c in raw_prereqs if str(c).strip()]

    coreqs: list[str] = []
    raw_coreqs = catalog_course.get("corequisites")
    if isinstance(raw_coreqs, list):
        coreqs = [str(c).strip() for c in raw_coreqs if str(c).strip()]

    if not prereq_groups and not coreqs:
        req_text = str(catalog_course.get("requirements_text") or "")
        prereq_match = re.search(
            r"Prerequisites?:\s*(.+?)(?:\.\s*(?:Corequisite|Recommended|Note|$)|$)",
            req_text,
            flags=re.IGNORECASE,
        )
        if prereq_match:
            clause = prereq_match.group(1)
            for part in re.split(r";|\band\b", clause, flags=re.IGNORECASE):
                codes = [
                    " ".join(m.split()).upper()
                    for m in re.findall(r"\b[A-Z]{2,4}\s+\d{3}[A-Z]?(?:/L)?\b", part)
                ]
                if codes:
                    prereq_groups.append(codes)

        coreq_match = re.search(
            r"Corequisites?:\s*(.+?)(?:\.\s*(?:Prerequisite|Recommended|Note|$)|$)",
            req_text,
            flags=re.IGNORECASE,
        )
        if coreq_match:
            coreqs = [
                " ".join(m.split()).upper()
                for m in re.findall(r"\b[A-Z]{2,4}\s+\d{3}[A-Z]?(?:/L)?\b", coreq_match.group(1))
            ]

    return prereq_groups, coreqs, min_grade


def check_course_eligibility(
    course_id: str,
    completed_courses: set[str],
    planned_course_ids: set[str],
    catalog_course: dict[str, Any] | None,
) -> tuple[bool, str]:
    """Check prerequisite AND-of-ORs groups and corequisites against completed + planned courses."""
    use_structured = catalog_course is not None and "prerequisites" not in catalog_course
    structured = (
        eligibility_from_requirements(course_id, completed_courses, planned_course_ids)
        if use_structured
        else None
    )
    if structured is not None:
        return structured
    prereq_groups, coreqs, min_grade = _extract_prereq_groups(course_id, catalog_course)

    for group in prereq_groups:
        if not any(code in completed_courses for code in group):
            return False, f"Missing prerequisite ({' OR '.join(group)}, min {min_grade})"

    available_with_term = completed_courses.union(planned_course_ids)
    for coreq in coreqs:
        if coreq not in available_with_term:
            return False, f"Missing corequisite {coreq}"

    return True, "Eligible"


def score_section(
    section: Section,
    student: StudentProfile | None,
    prefer_open_seats: bool = True,
) -> float:
    """Score a section on instructor rating plus optional student time/format preferences."""
    # Base score from instructor rating (1.0..5.0 mapped to 0.0..40.0)
    score = (section.instructor_rating - 1.0) * 10.0

    if prefer_open_seats and section.seats_available > 0:
        score += 5.0
    elif prefer_open_seats and section.seats_available == 0:
        score -= 8.0

    if student is None or not student.allows_profile_sharing:
        return round(score, 4)

    if student.format_preference != "no_preference":
        if section.delivery_format == student.format_preference:
            score += 12.0
        elif section.delivery_format == "hybrid" and student.format_preference in ("in_person", "online"):
            score += 4.0
        else:
            score -= 6.0

    if student.time_preference != "no_preference" and not section.asynchronous and section.start_minute is not None:
        start_hr = section.start_minute / 60.0
        if student.time_preference == "morning" and start_hr < 12.0:
            score += 10.0
        elif student.time_preference == "afternoon" and 12.0 <= start_hr < 17.0:
            score += 10.0
        elif student.time_preference == "evening" and start_hr >= 17.0:
            score += 10.0
        else:
            score -= 5.0

    if student.preferred_specializations and section.instructor_specializations:
        overlap = set(student.preferred_specializations).intersection(section.instructor_specializations)
        if overlap:
            score += 6.0 * len(overlap)

    return round(score, 4)


def synthesize_schedule(
    schedule: TermSchedule,
    target_courses: list[str],
    catalog_courses_by_id: dict[str, dict[str, Any]] | None = None,
    student: StudentProfile | None = None,
    max_units: float | None = None,
    require_open_seats: bool = False,
) -> ScheduleSolution:
    """Deterministically find a highest-scoring 0%-overlap section combination."""
    catalog_map = catalog_courses_by_id or {}
    effective_max_units = (
        float(max_units)
        if max_units is not None
        else float(student.max_units_per_term)
        if (student is not None and student.allows_profile_sharing)
        else 15.0
    )

    completed: set[str] = set()
    if student is not None and student.allows_profile_sharing:
        completed = student.completed_course_ids(min_grade="C-")

    normalized_targets: list[str] = []
    seen_targets: set[str] = set()
    for cid in target_courses:
        norm = resolve_course_id(
            " ".join(cid.strip().upper().split()), {s.course_id.upper() for s in schedule.sections}
        )
        if norm and norm not in seen_targets:
            seen_targets.add(norm)
            normalized_targets.append(norm)

    blocked: dict[str, str] = {}
    course_candidates: list[tuple[str, float, list[tuple[Section, float]]]] = []
    planned_set = set(normalized_targets)

    for cid in normalized_targets:
        cat_entry = catalog_map.get(cid) or catalog_map.get(resolve_course_id(cid, set(catalog_map)))
        eligible, reason = check_course_eligibility(
            course_id=cid,
            completed_courses=completed,
            planned_course_ids=planned_set,
            catalog_course=cat_entry,
        )
        if not eligible:
            blocked[cid] = reason
            continue

        units = infer_course_units(cid, cat_entry)
        matching_sections = [
            s
            for s in schedule.sections
            if s.course_id.upper() == cid
            and (not require_open_seats or s.seats_available > 0)
        ]
        if not matching_sections:
            blocked[cid] = f"No matching sections in {schedule.term}"
            continue

        scored = sorted(
            ((s, score_section(s, student=student)) for s in matching_sections),
            key=lambda pair: pair[1],
            reverse=True,
        )
        course_candidates.append((cid, units, scored))

    matrix = TimeBlockMatrix()
    best_selection: list[ScheduledSection] = []
    best_units = 0.0
    best_score = -1e18

    current_selection: list[ScheduledSection] = []

    def backtrack(idx: int, cur_units: float, cur_score: float) -> None:
        nonlocal best_selection, best_units, best_score

        if idx == len(course_candidates):
            if cur_score > best_score or (
                abs(cur_score - best_score) < 1e-9 and cur_units > best_units
            ):
                best_selection = list(current_selection)
                best_units = round(cur_units, 2)
                best_score = round(cur_score, 4)
            return

        _, units, candidates = course_candidates[idx]

        # Option A: place one non-overlapping section within unit budget
        placed_any = False
        if cur_units + units <= effective_max_units + 1e-9:
            for sec, sec_score in candidates:
                if matrix.can_place(sec):
                    placed_any = True
                    matrix.place(sec)
                    current_selection.append(ScheduledSection(section=sec, units=units))
                    backtrack(idx + 1, cur_units + units, cur_score + sec_score)
                    current_selection.pop()
                    matrix.remove(sec)

        # Option B: skip this course if no section fits or unit budget would be exceeded
        if not placed_any or cur_units + units > effective_max_units + 1e-9:
            backtrack(idx + 1, cur_units, cur_score)

    backtrack(0, 0.0, 0.0)

    solution = ScheduleSolution(
        term=schedule.term,
        selected=best_selection,
        total_units=round(best_units, 2),
        score=round(best_score if best_selection else 0.0, 4),
        blocked_courses=blocked,
        notes=[
            f"Max units budget: {effective_max_units:.1f}",
            f"Scheduled {len(best_selection)}/{len(normalized_targets)} requested courses with 0% overlap.",
        ],
    )
    if solution.has_any_time_overlap():
        raise RuntimeError("Invariant violation: overlapping sections in synthesized schedule.")
    return solution


def load_catalog_courses_map(catalog_path: Path = Path("data/csun_catalog.json")) -> dict[str, dict[str, Any]]:
    """Load catalog courses into a lookup dict keyed by uppercase course_id."""
    if not catalog_path.exists():
        return {}
    raw = json.loads(catalog_path.read_text(encoding="utf-8"))
    courses = raw.get("courses", []) if isinstance(raw, dict) else []
    result: dict[str, dict[str, Any]] = {}
    for item in courses:
        if isinstance(item, dict):
            cid = str(item.get("course_id") or "").strip().upper()
            if cid:
                result[cid] = item
    return result


def main() -> None:
    """CLI entrypoint for testing schedule loading and deterministic synthesis."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    parser = argparse.ArgumentParser(description="Synthesize a conflict-free schedule.")
    parser.add_argument(
        "--schedule", type=Path, default=Path("data/schedules/term_2027_fall.json")
    )
    parser.add_argument("--courses", nargs="+", required=True, help="Target course IDs.")
    parser.add_argument("--max-units", type=float, default=15.0, help="Unit cap.")
    args = parser.parse_args()

    try:
        term_sched = load_term_schedule(args.schedule)
        cat_map = load_catalog_courses_map()
        sol = synthesize_schedule(
            schedule=term_sched,
            target_courses=args.courses,
            catalog_courses_by_id=cat_map,
            max_units=args.max_units,
        )
        print(f"Term: {sol.term} | Units: {sol.total_units} | Score: {sol.score}")
        for item in sol.selected:
            s = item.section
            if s.asynchronous:
                time_str = "Async Online"
            else:
                days_str = ",".join(s.days)
                time_str = (
                    f"{days_str} {minutes_to_hhmm(s.start_minute)}-{minutes_to_hhmm(s.end_minute)}"
                )
            print(
                f"  - {s.course_id} (Sec {s.section_id}, {item.units}u): {time_str} "
                f"[{s.delivery_format}] | Prof. {s.instructor} ({s.instructor_rating})"
            )
        if sol.blocked_courses:
            print("Blocked:", sol.blocked_courses)
    except (OSError, FileNotFoundError, RuntimeError, ValueError) as exc:
        LOGGER.error("Schedule synthesis failed: %s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
